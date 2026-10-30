from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Case, IntegerField, When
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogCurationItem
from pipes.catalog.utils import get_or_create_curator_group, user_can_curate


class CatalogCurationView(LoginRequiredMixin, View):
    """Per-catalog curation management page: curator assignment (Admin-only)
    plus the list of this catalog's items with their curation status
    (visible to Admin or Curator) — see ADR 0020 §6.

    Unlike the exact-match check that gates an actual status change
    (CatalogItemCurateView / user_can_curate), access to this page itself
    follows normal ladder convention: a Catalog Admin can open it too, since
    assigning curators is an Admin action performed from here.
    """

    def get(self, request, pk, *args, **kwargs):
        catalog = get_object_or_404(Catalog, pk=pk)
        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, catalog, min_level=5)
        is_curator = is_admin or user_can_curate(request.user, catalog)
        if not is_curator:
            raise PermissionDenied

        # Pending items (uncurated, then in_curation) sort before curated ones.
        status_order = Case(
            When(status=CatalogCurationItem.Status.UNCURATED, then=0),
            When(status=CatalogCurationItem.Status.IN_CURATION, then=1),
            When(status=CatalogCurationItem.Status.CURATED, then=2),
            output_field=IntegerField(),
        )
        curation_items = (
            CatalogCurationItem.objects.filter(catalog=catalog)
            .select_related('item__entity', 'item__entity_version')
            .annotate(status_order=status_order)
            .order_by('status_order', '-item__created_at')
        )

        ctx = {
            'catalog': catalog,
            'is_admin': is_admin,
            'is_curator': is_curator,
            'curation_items': curation_items,
        }
        if is_admin:
            curator_group = get_or_create_curator_group(catalog)
            ctx['curator_members'] = curator_group.memberships.select_related('user').order_by('user__email')

        return render(request, 'catalog-curation.html', ctx)
