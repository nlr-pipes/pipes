from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.views import View

from pipes.catalog.helpers import lifecycle
from pipes.catalog.helpers.lifecycle import TransitionError
from pipes.catalog.helpers.visibility import user_can_curate_item
from pipes.catalog.models import Catalog, CatalogItem


class CatalogItemMoveGroupView(LoginRequiredMixin, View):
    """A Curator or Admin at the item's own scope (ADR 0029 §7) moves it into
    a different group, or to ungrouped, within its own catalog — independent
    of `CatalogUpdateView`'s bulk group assignment, for a single immediate,
    audited move. Touches only `CatalogItem.group`; curation and publication
    state are untouched. Permission is checked against the item's *current*
    scope (catalog-wide, its current group, or ungrouped) — moving it doesn't
    require any standing on the destination group."""

    http_method_names = ['post', 'options']

    def post(self, request, pk, item_pk, *args, **kwargs):
        catalog = get_object_or_404(Catalog, pk=pk)
        item = get_object_or_404(
            CatalogItem.objects.select_related('entity', 'group'), pk=item_pk, catalog=catalog)
        if not user_can_curate_item(request.user, item):
            raise PermissionDenied

        group = None
        group_id = request.POST.get('group_id', '').strip()
        if group_id:
            if not group_id.isdecimal():
                raise Http404
            group = get_object_or_404(catalog.groups, pk=group_id)

        try:
            lifecycle.set_group(item, request.user, group)
        except TransitionError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(
                request,
                f'Moved {item.entity.name} to {group.name if group else "Ungrouped Items"}.')
        return redirect('catalog_detail', pk=catalog.pk)
