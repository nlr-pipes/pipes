from urllib.parse import urlencode

from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.helpers.visibility import pending_visibility, status_visible_items
from pipes.catalog.models import CatalogGroup, CatalogItemStatus
from pipes.catalog.helpers.utils import (
    get_visible_catalogs,
    item_sort_key,
    user_can_curate,
    user_can_curate_any_scope,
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

        # Sections are built from this catalog's own CatalogItem rows (ADR 0029 §8, §10).
        # Rows without a live copy are visible to RBAC-bound viewers as status only: they
        # render as status cards and never match on metadata. Names, types, facets and
        # search read live_metadata only. The one exception is a status-only card's
        # description, taken from the pending copy for viewers who may see pending content.
        rows = list(
            status_visible_items(request.user, catalog=catalog).select_related('entity')
        )
        groups = list(CatalogGroup.objects.filter(catalog=catalog).order_by('order', 'name'))
        sees_pending = pending_visibility(request.user, catalog, groups)
        for row in rows:
            row.meta = row.live_metadata or {}
            row.is_status_only = not row.has_live
            row.display_name = row.meta.get('display_name') or row.meta.get('name') or row.entity.name
            if row.is_status_only and sees_pending(row):
                row.card_description = (row.pending_metadata or {}).get('description')
                # Not curated yet: show the pending logo to the viewers who may see pending content.
                row.card_logo = row.pending_logo or None
            else:
                row.card_description = row.meta.get('description')
            if not (row.is_status_only and sees_pending(row)):
                row.card_logo = row.live_logo
        rows.sort(key=item_sort_key)

        rows_by_group = {}
        for row in rows:
            rows_by_group.setdefault(row.group_id, []).append(row)
        groups_with_items = [
            {'group': group, 'items': rows_by_group.get(group.pk, [])} for group in groups
        ]
        grouped_ids = {g.pk for g in groups}
        ungrouped_items = [r for r in rows if r.group_id not in grouped_ids]
        grouped_item_ids = {r.pk for r in rows if r.group_id in grouped_ids}

        view_mode = request.GET.get('view', 'grid')
        if view_mode not in ('list', 'grid'):
            view_mode = 'grid'

        q = request.GET.get('q', '').strip()
        has_items = bool(grouped_item_ids or ungrouped_items)

        # Facet options are computed from the full (unfiltered-by-facet) item set so the
        # dropdown always offers every available choice, regardless of current selection.
        all_items = [i for gd in groups_with_items for i in gd['items']] + ungrouped_items
        total_items = len(all_items)
        all_types = sorted({
            i.meta.get('type') for i in all_items
            if i.meta.get('type')
        })
        # Only offer the Group facet when the catalog actually has groups defined.
        group_options = []
        if groups_with_items:
            group_options = [{'value': str(gd['group'].pk), 'label': gd['group'].name} for gd in groups_with_items]
            if ungrouped_items:
                group_options.append({'value': UNGROUPED_FILTER_VALUE, 'label': 'Other Items'})

        # Curation status facet: the status the card badge shows (display_status), offered
        # only when the visible items hold more than one, so a curated-only view has none.
        present_statuses = {str(i.display_status) for i in all_items}
        status_options = [
            {'value': value, 'label': label}
            for value, label in CatalogItemStatus.choices if value in present_statuses
        ]
        if len(status_options) < 2:
            status_options = []
        status_labels = dict(CatalogItemStatus.choices)

        # Visibility facet: the item's public approval. Always offered to a logged-in viewer
        # (both choices, even when the visible items share one value); an anonymous visitor
        # only ever sees Approved Public items, so there is nothing to filter.
        visibility_labels = {'public': 'Approved Public', 'not_public': 'Not Public'}
        visibility_options = (
            [] if is_public_view
            else [{'value': v, 'label': label} for v, label in visibility_labels.items()]
        )

        selected_kinds = set(request.GET.getlist('kind'))
        selected_visibility = set(request.GET.getlist('visibility'))
        selected_statuses = set(request.GET.getlist('status'))
        selected_types = set(request.GET.getlist('type'))
        selected_groups = set(request.GET.getlist('group'))

        if q:
            q_lower = q.lower()

            def _matches_q(item):
                if item.is_status_only:
                    return q_lower in (item.entity.name or '').lower()
                return q_lower in str(item.live_metadata).lower()
        else:
            def _matches_q(item):
                return True

        def _matches_facets(item):
            if selected_kinds and item.entity.kind not in selected_kinds:
                return False
            if selected_types and item.meta.get('type') not in selected_types:
                return False
            if selected_statuses and str(item.display_status) not in selected_statuses:
                return False
            if selected_visibility and ('public' if item.approved_public else 'not_public') not in selected_visibility:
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

        shown_items = sum(len(gd['items']) for gd in groups_with_items) + len(ungrouped_items)
        has_search_results = any(gd['items'] for gd in groups_with_items) or bool(ungrouped_items)
        active_filter_count = (len(selected_kinds) + len(selected_types)
                               + len(selected_statuses) + len(selected_visibility) + len(selected_groups))
        has_active_filters = active_filter_count > 0

        # Precompute querystring helpers for links that must preserve current filter/search state.
        base_params = [('q', q)] if q else []
        base_params += [('kind', v) for v in sorted(selected_kinds)]
        base_params += [('type', v) for v in sorted(selected_types)]
        base_params += [('status', v) for v in sorted(selected_statuses)]
        base_params += [('visibility', v) for v in sorted(selected_visibility)]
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
        for v in sorted(selected_statuses):
            active_filters.append({'label': status_labels.get(v, v), 'remove_qs': _qs(drop=('status', v))})
        for v in sorted(selected_visibility):
            active_filters.append({'label': visibility_labels.get(v, v), 'remove_qs': _qs(drop=('visibility', v))})
        for v in sorted(selected_groups):
            label = next((g['label'] for g in group_options if g['value'] == v), v)
            active_filters.append({'label': label, 'remove_qs': _qs(drop=('group', v))})

        clear_filters_qs = urlencode(([('q', q)] if q else []) + [('view', view_mode)])

        return render(request, 'catalog-browse.html', {
            'catalog': catalog,
            'groups_with_items': groups_with_items,
            'ungrouped_items': ungrouped_items,
            'has_items': has_items,
            'total_items': total_items,
            'shown_items': shown_items,
            'has_search_results': has_search_results,
            'is_admin': is_admin,
            'is_curator': is_curator,
            'view_mode': view_mode,
            'q': q,
            'all_types': all_types,
            'group_options': group_options,
            'status_options': status_options,
            'visibility_options': visibility_options,
            'selected_visibility': selected_visibility,
            'selected_statuses': selected_statuses,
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
        })
