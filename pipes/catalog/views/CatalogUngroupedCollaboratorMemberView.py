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
from pipes.catalog.models import Catalog, CatalogUngroupedScope
from pipes.catalog.helpers.utils import render_catalog_ungrouped_collaborators


class CatalogUngroupedCollaboratorMemberView(LoginRequiredMixin, View):
    """Bundles add/remove/role-update member actions for a Catalog's ungrouped-scope collaborator groups.

    Gated on resource-admin of the Catalog (min_level=5) — a CatalogUngroupedScope has no
    own-admin concept — not group-internal-admin, so a Catalog Admin can manage membership
    of any group bound to the ungrouped scope, even one they do not themselves belong to.

    `gid` is always re-validated against a GroupResourceBinding on this specific
    CatalogUngroupedScope — being Admin of the catalog must never let you touch a group's
    membership just because you guessed its id; the group has to actually belong to this
    scope.
    """

    def _get_scope_and_group(self, request, pk, gid):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=5):
            return catalog, None, None, HttpResponseForbidden()
        scope = get_object_or_404(CatalogUngroupedScope, catalog=catalog)
        group = get_object_or_404(AccessGroup, pk=gid)
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        if not GroupResourceBinding.objects.filter(group=group, content_type=ct, object_id=scope.pk).exists():
            return catalog, scope, None, HttpResponseForbidden()
        # Editing the roster changes access on every resource the group is bound to, not
        # just this one — require group-internal Admin, or resource-admin everywhere the
        # group reaches, so an ungrouped-scope Admin can't attach-then-self-promote into
        # a group to escalate onto unrelated resources.
        if not user_is_admin_on_every_binding(request.user, group, excluding_resource=scope):
            return catalog, scope, None, HttpResponseForbidden()
        return catalog, scope, group, None

    def post_add_member(self, request, pk, gid):
        catalog, scope, group, forbidden = self._get_scope_and_group(request, pk, gid)
        if forbidden:
            return forbidden

        user_id = request.POST.get('user_id')
        role_id = request.POST.get('role_id')
        error = add_group_member(group, user_id, role_id)

        return render_catalog_ungrouped_collaborators(request, catalog, error=error)

    def post_remove_member(self, request, pk, gid, uid):
        catalog, scope, group, forbidden = self._get_scope_and_group(request, pk, gid)
        if forbidden:
            return forbidden

        error = remove_group_member(group, uid)

        return render_catalog_ungrouped_collaborators(request, catalog, error=error)

    def post_update_role(self, request, pk, gid, uid):
        catalog, scope, group, forbidden = self._get_scope_and_group(request, pk, gid)
        if forbidden:
            return forbidden

        role_id = request.POST.get('role_id')
        error = update_group_member_role(group, uid, role_id)

        return render_catalog_ungrouped_collaborators(request, catalog, error=error)
