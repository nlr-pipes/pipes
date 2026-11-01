from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import GroupMembership
from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import CatalogGroup
from pipes.catalog.utils import curator_scope_context, find_group_curator_group

_ADD_URL = 'catalog_group_curator_add'
_REMOVE_URL = 'catalog_group_curator_remove'


class CatalogGroupCuratorRemoveView(LoginRequiredMixin, View):
    """Catalog Admin revokes a user's group-scoped Curator role.

    Same permission pattern as CatalogGroupCuratorAddView.
    """

    def post(self, request, pk, cgid, uid):
        catalog_group = get_object_or_404(CatalogGroup.objects.select_related('catalog'), pk=cgid)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog_group.catalog, min_level=5):
            return HttpResponseForbidden()

        # Read-only lookup — removing a member can never need to create the
        # group; if it doesn't exist yet there's nothing to remove.
        curator_group = find_group_curator_group(catalog_group)
        if curator_group is not None:
            GroupMembership.objects.filter(user_id=uid, group=curator_group).delete()

        ctx = curator_scope_context(curator_group, _ADD_URL, _REMOVE_URL, [pk, cgid])
        return render(request, 'partials/curator-scope.html', ctx)
