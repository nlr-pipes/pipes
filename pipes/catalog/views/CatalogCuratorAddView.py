from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessRole, GroupMembership
from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog
from pipes.catalog.utils import get_or_create_curator_group


class CatalogCuratorAddView(LoginRequiredMixin, View):
    """Catalog Admin grants a user the Curator role on this catalog.

    Narrow permission carve-out (see ADR 0020 §2): membership of the
    catalog's dedicated curator group is managed by Catalog Admin, not by
    the normal group-internal-Admin gate (`user_level_in_group`) that governs
    every other AccessGroup's membership.
    """

    def post(self, request, pk):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=5):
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
            curator_group = get_or_create_curator_group(catalog)
            _, created = GroupMembership.objects.get_or_create(
                user=user, group=curator_group, defaults={'role': curator_role},
            )
            if not created:
                error = f'{user.email or user.username} is already a curator on this catalog.'

        return render(request, 'partials/curators.html', self._context(catalog, error))

    def _context(self, catalog, error=None):
        curator_group = get_or_create_curator_group(catalog)
        members = curator_group.memberships.select_related('user').order_by('user__email')
        return {
            'catalog': catalog,
            'curator_members': members,
            'error': error,
        }
