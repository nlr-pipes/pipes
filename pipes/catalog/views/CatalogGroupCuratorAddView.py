from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessRole, GroupMembership
from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import CatalogGroup
from pipes.catalog.utils import curator_scope_context, get_or_create_group_curator_group

_ADD_URL = 'catalog_group_curator_add'
_REMOVE_URL = 'catalog_group_curator_remove'


class CatalogGroupCuratorAddView(LoginRequiredMixin, View):
    """Catalog Admin grants a user the Curator role scoped to just this one
    CatalogGroup ("section") — see ADR 0020 §2, extended to the group scope.

    Permission check is against the parent Catalog (a CatalogGroup has no own
    admin concept), same pattern as CatalogGroupAccessGroupAddView.
    """

    def post(self, request, pk, cgid):
        catalog_group = get_object_or_404(CatalogGroup.objects.select_related('catalog'), pk=cgid)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog_group.catalog, min_level=5):
            return HttpResponseForbidden()

        identifier = request.POST.get('user_identifier', '').strip()
        error = None
        user = None
        if not identifier:
            error = 'Please enter a username or email.'
        else:
            user = User.objects.filter(
                Q(username__iexact=identifier) | Q(email__iexact=identifier),
                is_active=True,
            ).first()
            if user is None:
                error = f'No active user found matching "{identifier}".'

        if error is None:
            curator_role = AccessRole.objects.get(name='Curator')
            curator_group = get_or_create_group_curator_group(catalog_group)
            _, created = GroupMembership.objects.get_or_create(
                user=user, group=curator_group, defaults={'role': curator_role},
            )
            if not created:
                error = f'{user.email or user.username} is already a curator of this section.'

        curator_group = get_or_create_group_curator_group(catalog_group)
        ctx = curator_scope_context(curator_group, _ADD_URL, _REMOVE_URL, [pk, cgid], error=error)
        return render(request, 'partials/curator-scope.html', ctx)
