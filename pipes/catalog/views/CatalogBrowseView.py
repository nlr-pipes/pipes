from urllib.parse import urlencode

from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogItem
from pipes.catalog.utils import (
    get_visible_catalogs,
    user_can_curate,
    user_can_curate_any_scope,
    user_can_curate_group,
    user_can_curate_ungrouped,
)

UNGROUPED_FILTER_VALUE = 'ungrouped'


class CatalogBrowseView(View):
    """Browse page for one catalog. Anonymous visitors may reach this page
    only for a public catalog (enforced by get_visible_catalogs, same as
    CatalogListView) and always see the curated-only, non-curator view —
    every curator/admin check below resolves to False for an unauthenticated
    user (user_has_role_on_object and user_can_curate* all require a user
    pk), so no extra anonymous-specific branching is needed here."""

    def get(self, request, pk):
        catalog = get_object_or_404(get_visible_catalogs(request.user), pk=pk)
        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, catalog, min_level=5)
        is_catalog_wide_curator = is_admin or user_can_curate(request.user, catalog)
        is_curator = is_catalog_wide_curator or user_can_curate_any_scope(request.user, catalog)
        is_public_view = not request.user.is_authenticated

        # Curation status is per-catalog (see ADR 0020) — looked up via this catalog's own
        # CatalogCurationItem rows, not the global CatalogItem.status. A curator needs to see
        # not-yet-curated items to curate them, same as Admin — CatalogGroup-level RBAC affects
        # editability, not visibility (ADR 0012). This must be scoped PER SECTION, though: a
        # group-scoped curator sees uncurated items only in their own group (or catalog-wide,
        # via is_catalog_wide_curator) — not every other group's uncurated items too.
        curation_status_by_item_id = dict(
            CatalogCurationItem.objects.filter(catalog=catalog).values_list('item_id', 'status')
        )
        # Anonymous visitors additionally require approved_public=True (ADR 0023) —
        # "curated" alone only means internally reviewed, not cleared for public
        # internet exposure.
        approved_public_by_item_id = dict(
            CatalogCurationItem.objects.filter(catalog=catalog).values_list('item_id', 'approved_public')
        )

        def _is_curated(item):
            if curation_status_by_item_id.get(item.pk) != CatalogCurationItem.Status.CURATED:
                return False
            if is_public_view:
                return approved_public_by_item_id.get(item.pk, False)
            return True

        items_prefetch = Prefetch(
            'items',
            queryset=CatalogItem.objects.select_related('entity_version', 'entity'),
        )
        groups = list(
            CatalogGroup.objects.filter(catalog=catalog)
            .prefetch_related(items_prefetch)
            .order_by('order', 'name')
        )

        grouped_item_ids = set()
        groups_with_items = []
        for group in groups:
            group_can_see_uncurated = (
                is_catalog_wide_curator or user_can_curate_group(request.user, group)
            )
            group_items = list(group.items.all())
            grouped_item_ids.update(i.pk for i in group_items)
            items = group_items if group_can_see_uncurated else [i for i in group_items if _is_curated(i)]
            groups_with_items.append({'group': group, 'items': items})

        ungrouped_can_see_uncurated = (
            is_catalog_wide_curator or user_can_curate_ungrouped(request.user, catalog)
        )
        ungrouped_qs = catalog.items.select_related('entity_version', 'entity').exclude(pk__in=grouped_item_ids)
        ungrouped_items = (
            list(ungrouped_qs) if ungrouped_can_see_uncurated else [i for i in ungrouped_qs if _is_curated(i)]
        )

        view_mode = request.GET.get('view', 'grid')
        if view_mode not in ('list', 'grid'):
            view_mode = 'grid'

        q = request.GET.get('q', '').strip()
        has_items = bool(grouped_item_ids or ungrouped_items)

        # Facet options are computed from the full (unfiltered-by-facet) item set so the
        # dropdown always offers every available choice, regardless of current selection.
        all_items = [i for gd in groups_with_items for i in gd['items']] + ungrouped_items
        all_types = sorted({
            i.entity_version.metadata.get('type') for i in all_items
            if i.entity_version.metadata.get('type')
        })
        # Only offer the Group facet when the catalog actually has groups defined.
        group_options = []
        if groups_with_items:
            group_options = [{'value': str(gd['group'].pk), 'label': gd['group'].name} for gd in groups_with_items]
            if ungrouped_items:
                group_options.append({'value': UNGROUPED_FILTER_VALUE, 'label': 'Other Items'})

        selected_kinds = set(request.GET.getlist('kind'))
        selected_types = set(request.GET.getlist('type'))
        selected_groups = set(request.GET.getlist('group'))

        if q:
            q_lower = q.lower()

            def _matches_q(item):
                return q_lower in str(item.entity_version.metadata).lower()
        else:
            def _matches_q(item):
                return True

        def _matches_facets(item):
            if selected_kinds and item.entity.kind not in selected_kinds:
                return False
            if selected_types and item.entity_version.metadata.get('type') not in selected_types:
                return False
            return True

        def _matches(item):
            return _matches_q(item) and _matches_facets(item)

        groups_with_items = [
            {'group': gd['group'], 'items': [i for i in gd['items'] if _matches(i)]}
            for gd in groups_with_items
            if not selected_groups or str(gd['group'].pk) in selected_groups
        ]
        ungrouped_items = (
            [i for i in ungrouped_items if _matches(i)]
            if (not selected_groups or UNGROUPED_FILTER_VALUE in selected_groups)
            else []
        )

        has_search_results = any(gd['items'] for gd in groups_with_items) or bool(ungrouped_items)
        active_filter_count = len(selected_kinds) + len(selected_types) + len(selected_groups)
        has_active_filters = active_filter_count > 0

        # Precompute querystring helpers for links that must preserve current filter/search state.
        base_params = [('q', q)] if q else []
        base_params += [('kind', v) for v in sorted(selected_kinds)]
        base_params += [('type', v) for v in sorted(selected_types)]
        base_params += [('group', v) for v in sorted(selected_groups)]

        def _qs(view=None, drop=None):
            params = [p for p in base_params if p != drop] if drop else list(base_params)
            params.append(('view', view or view_mode))
            return urlencode(params)

        active_filters = []
        for v in sorted(selected_kinds):
            label = 'Model' if v == 'catalog_model' else 'Dataset'
            active_filters.append({'label': label, 'remove_qs': _qs(drop=('kind', v))})
        for v in sorted(selected_types):
            active_filters.append({'label': v, 'remove_qs': _qs(drop=('type', v))})
        for v in sorted(selected_groups):
            label = next((g['label'] for g in group_options if g['value'] == v), v)
            active_filters.append({'label': label, 'remove_qs': _qs(drop=('group', v))})

        clear_filters_qs = urlencode(([('q', q)] if q else []) + [('view', view_mode)])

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
            'all_types': all_types,
            'group_options': group_options,
            'selected_kinds': selected_kinds,
            'selected_types': selected_types,
            'selected_groups': selected_groups,
            'has_active_filters': has_active_filters,
            'active_filter_count': active_filter_count,
            'active_filters': active_filters,
            'clear_filters_qs': clear_filters_qs,
            'list_qs': _qs(view='list'),
            'grid_qs': _qs(view='grid'),
            'right_sidebar_hidden': True,
            'left_sidebar_hidden': is_public_view,
            'is_public_view': is_public_view,
            'curation_status_by_item_id': curation_status_by_item_id,
        })
