from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ObjectDoesNotExist
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from pipes.access.models import AccessGroup, AccessRole, GroupResourceBinding
from pipes.access.utils import user_level_in_group
from pipes.access.views.AccessGroupListView import (
    _section_from_request, _group_list_url, _group_detail_url, _group_delete_url,
)
from pipes.catalog.models import Catalog, CatalogGroup, CatalogUngroupedScope


def _resource_url(resource):
    """Resolve a detail-page URL for a bound resource, or None if unknown/unsupported."""
    if isinstance(resource, Catalog):
        return reverse('catalog_detail', args=[resource.pk])
    if isinstance(resource, CatalogGroup):
        return reverse('catalog_detail', args=[resource.catalog_id])
    if isinstance(resource, CatalogUngroupedScope):
        return reverse('catalog_curation', args=[resource.catalog_id])
    return None


def _build_bound_resources(group):
    """One entry per GroupResourceBinding on `group`: {'resource', 'url', 'roles'}.

    A dangling binding (resource deleted out from under it) is skipped rather than
    raising. `roles` is the same list on every row — a group's role roster doesn't
    vary by which resource it's bound to.
    """
    roles = list(AccessRole.objects.filter(group_memberships__group=group).distinct())
    bound_resources = []
    for binding in GroupResourceBinding.objects.filter(group=group):
        try:
            resource = binding.content_type.get_object_for_this_type(pk=binding.object_id)
        except ObjectDoesNotExist:
            continue
        bound_resources.append({
            'resource': resource,
            'url': _resource_url(resource),
            'roles': roles,
        })
    return bound_resources


class AccessGroupDeleteView(LoginRequiredMixin, View):

    def post(self, request, pk, *args, **kwargs):
        section = _section_from_request(request)
        group = get_object_or_404(AccessGroup, pk=pk)
        if user_level_in_group(request.user, group) < 5:
            return HttpResponseForbidden('You do not have permission to delete this group.')
        binding_count = GroupResourceBinding.objects.filter(group=group).count()
        if binding_count > 0:
            return render(request, 'access-group-confirm-delete.html', {
                'right_sidebar_expanded': True,
                'section': section,
                'group': group,
                'bound_resources': _build_bound_resources(group),
                'group_list_url': _group_list_url(section),
                'group_detail_url': _group_detail_url(section, group.pk),
            })
        group.delete()
        return redirect(_group_list_url(section))
