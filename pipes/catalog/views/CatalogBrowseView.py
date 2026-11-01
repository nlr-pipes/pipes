from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogItem
from pipes.catalog.utils import get_visible_catalogs, user_can_curate_any_scope


class CatalogBrowseView(LoginRequiredMixin, View):

    def get(self, request, pk):
        catalog = get_object_or_404(get_visible_catalogs(request.user), pk=pk)
        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, catalog, min_level=5)
        is_curator = is_admin or user_can_curate_any_scope(request.user, catalog)

        # Curation status is per-catalog (see ADR 0020) — filter against this
        # catalog's own CatalogCurationItem rows, not the global CatalogItem.status.
        status_filter = (
            Q()
            if is_admin
            else Q(curation_entries__catalog=catalog, curation_entries__status=CatalogCurationItem.Status.CURATED)
        )

        items_prefetch = Prefetch(
            'items',
            queryset=CatalogItem.objects.filter(status_filter).select_related('entity_version', 'entity'),
        )
        groups = list(
            CatalogGroup.objects.filter(catalog=catalog)
            .prefetch_related(items_prefetch)
            .order_by('order', 'name')
        )

        grouped_item_ids = set()
        groups_with_items = []
        for group in groups:
            items = list(group.items.all())
            for item in items:
                grouped_item_ids.add(item.pk)
            groups_with_items.append({'group': group, 'items': items})

        ungrouped_items = list(
            catalog.items.filter(status_filter).select_related('entity_version', 'entity')
            .exclude(pk__in=grouped_item_ids)
        )

        curation_status_by_item_id = dict(
            CatalogCurationItem.objects.filter(catalog=catalog).values_list('item_id', 'status')
        )

        view_mode = request.GET.get('view', 'grid')
        if view_mode not in ('list', 'grid'):
            view_mode = 'grid'

        q = request.GET.get('q', '').strip()
        has_items = bool(grouped_item_ids or ungrouped_items)

        if q:
            q_lower = q.lower()

            def _matches(item):
                return q_lower in str(item.entity_version.metadata).lower()

            groups_with_items = [
                {'group': gd['group'], 'items': [i for i in gd['items'] if _matches(i)]}
                for gd in groups_with_items
            ]
            ungrouped_items = [i for i in ungrouped_items if _matches(i)]

        has_search_results = any(gd['items'] for gd in groups_with_items) or bool(ungrouped_items)

        return render(request, 'catalog-browse.html', {
            'catalog': catalog,
            'groups_with_items': groups_with_items,
            'ungrouped_items': ungrouped_items,
            'has_items': has_items,
            'has_search_results': has_search_results,
            'is_admin': is_admin,
            'is_curator': is_curator,
            'view_mode': view_mode,
            'q': q,
            'right_sidebar_hidden': True,
            'curation_status_by_item_id': curation_status_by_item_id,
        })
