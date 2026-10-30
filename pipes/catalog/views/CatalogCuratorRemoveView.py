from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import GroupMembership
from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog
from pipes.catalog.utils import get_or_create_curator_group


class CatalogCuratorRemoveView(LoginRequiredMixin, View):
    """Catalog Admin revokes a user's Curator role on this catalog.

    Same narrow permission carve-out as CatalogCuratorAddView — see ADR 0020 §2.
    """

    def post(self, request, pk, uid):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=5):
            return HttpResponseForbidden()

        curator_group = get_or_create_curator_group(catalog)
        GroupMembership.objects.filter(user_id=uid, group=curator_group).delete()

        members = curator_group.memberships.select_related('user').order_by('user__email')
        return render(request, 'partials/curators.html', {
            'catalog': catalog,
            'curator_members': members,
        })
