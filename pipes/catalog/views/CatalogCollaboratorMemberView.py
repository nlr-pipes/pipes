from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import AccessGroup
from pipes.access.utils import (
    add_group_member,
    remove_group_member,
    render_collaborators_partial,
    update_group_member_role,
    user_has_role_on_object,
)
from pipes.catalog.models import Catalog

_ADD_URL = 'catalog_access_group_add'
_REVOKE_URL = 'catalog_access_group_revoke'


class CatalogCollaboratorMemberView(LoginRequiredMixin, View):
    """Bundles add/remove/role-update member actions for a Catalog's collaborator groups.

    Gated on resource-admin (Catalog, min_level=5) — not group-internal-admin — so a
    Catalog Admin can manage membership of any group bound to the catalog, even one
    they do not themselves belong to.
    """

    def post_add_member(self, request, pk, gid):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=5):
            return HttpResponseForbidden()
        group = get_object_or_404(AccessGroup, pk=gid)

        user_id = request.POST.get('user_id')
        role_id = request.POST.get('role_id')
        error = add_group_member(group, user_id, role_id)

        return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL, error=error)

    def post_remove_member(self, request, pk, gid, uid):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=5):
            return HttpResponseForbidden()
        group = get_object_or_404(AccessGroup, pk=gid)

        error = remove_group_member(group, uid)

        return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL, error=error)

    def post_update_role(self, request, pk, gid, uid):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=5):
            return HttpResponseForbidden()
        group = get_object_or_404(AccessGroup, pk=gid)

        role_id = request.POST.get('role_id')
        error = update_group_member_role(group, uid, role_id)

        return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL, error=error)
