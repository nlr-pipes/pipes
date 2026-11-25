from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import AccessGroup, GroupResourceBinding
from pipes.access.utils import (
    add_group_member,
    remove_group_member,
    update_group_member_role,
    user_has_role_on_object,
    user_is_admin_on_every_binding,
)
from pipes.catalog.models import CatalogGroup
from pipes.catalog.helpers.utils import render_catalog_group_collaborators


class CatalogGroupCollaboratorMemberView(LoginRequiredMixin, View):
    """Bundles add/remove/role-update member actions for a CatalogGroup's collaborator groups.

    Gated on resource-admin of the PARENT Catalog (min_level=5) — a CatalogGroup has no
    own-admin concept — not group-internal-admin, so a Catalog Admin can manage membership
    of any group bound to the catalog group, even one they do not themselves belong to.

    `gid` is always re-validated against a GroupResourceBinding on this specific
    CatalogGroup — being Admin of the parent catalog must never let you touch a group's
    membership just because you guessed its id; the group has to actually belong to this
    CatalogGroup.
    """

    def _get_catalog_group_and_group(self, request, pk, cgid, gid):
        catalog_group = get_object_or_404(CatalogGroup.objects.select_related('catalog'), pk=cgid)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog_group.catalog, min_level=5):
            return catalog_group, None, HttpResponseForbidden()
        group = get_object_or_404(AccessGroup, pk=gid)
        ct = ContentType.objects.get_for_model(CatalogGroup)
        if not GroupResourceBinding.objects.filter(group=group, content_type=ct, object_id=catalog_group.pk).exists():
            return catalog_group, None, HttpResponseForbidden()
        # Editing the roster changes access on every resource the group is bound to, not
        # just this one — require group-internal Admin, or resource-admin everywhere the
        # group reaches, so a catalog group Admin can't attach-then-self-promote into
        # a group to escalate onto unrelated resources.
        if not user_is_admin_on_every_binding(request.user, group, excluding_resource=catalog_group):
            return catalog_group, None, HttpResponseForbidden()
        return catalog_group, group, None

    def post_add_member(self, request, pk, cgid, gid):
        catalog_group, group, forbidden = self._get_catalog_group_and_group(request, pk, cgid, gid)
        if forbidden:
            return forbidden

        user_id = request.POST.get('user_id')
        role_id = request.POST.get('role_id')
        error = add_group_member(group, user_id, role_id)

        template_name = (
            'partials/curation-section-access.html' if request.POST.get('_render') == 'inline' else None
        )
        return render_catalog_group_collaborators(
            request, catalog_group, error=error, template_name=template_name
        )

    def post_remove_member(self, request, pk, cgid, gid, uid):
        catalog_group, group, forbidden = self._get_catalog_group_and_group(request, pk, cgid, gid)
        if forbidden:
            return forbidden

        error = remove_group_member(group, uid)

        template_name = (
            'partials/curation-section-access.html' if request.POST.get('_render') == 'inline' else None
        )
        return render_catalog_group_collaborators(
            request, catalog_group, error=error, template_name=template_name
        )

    def post_update_role(self, request, pk, cgid, gid, uid):
        catalog_group, group, forbidden = self._get_catalog_group_and_group(request, pk, cgid, gid)
        if forbidden:
            return forbidden

        role_id = request.POST.get('role_id')
        error = update_group_member_role(group, uid, role_id)

        template_name = (
            'partials/curation-section-access.html' if request.POST.get('_render') == 'inline' else None
        )
        return render_catalog_group_collaborators(
            request, catalog_group, error=error, template_name=template_name
        )
