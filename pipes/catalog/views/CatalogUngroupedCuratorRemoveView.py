from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import GroupMembership
from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog
from pipes.catalog.utils import curator_scope_context, find_ungrouped_curator_group

_ADD_URL = 'catalog_ungrouped_curator_add'
_REMOVE_URL = 'catalog_ungrouped_curator_remove'


class CatalogUngroupedCuratorRemoveView(LoginRequiredMixin, View):
    """Catalog Admin revokes a user's ungrouped-scoped Curator role.

    Same permission pattern as CatalogUngroupedCuratorAddView.
    """

    def post(self, request, pk, uid):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=5):
            return HttpResponseForbidden()

        # Read-only lookup — removing a member can never need to create the
        # group; if it doesn't exist yet there's nothing to remove.
        curator_group = find_ungrouped_curator_group(catalog)
        if curator_group is not None:
            GroupMembership.objects.filter(user_id=uid, group=curator_group).delete()

        ctx = curator_scope_context(curator_group, _ADD_URL, _REMOVE_URL, [catalog.pk])
        return render(request, 'partials/curator-scope.html', ctx)
