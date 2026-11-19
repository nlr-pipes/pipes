from urllib.parse import urlencode

from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.catalog.helpers.utils import (
    get_user_role_on_catalog_item,
    get_visible_catalog_items,
    get_visible_catalogs,
)
from pipes.catalog.models import CatalogCurationItem, CatalogGroup
from pipes.family.helpers.schema_collections import walk_collection_view
from pipes.family.utils import get_catalog_schema_class, get_collection_view_extractor

UNGROUPED_FILTER_VALUE = 'ungrouped'
COLLECTION_VIEW_NAME = 'catalog_data_examples'
TRI_STATE_VALUES = ('yes', 'no')

# Row keys whose values are joined into the `q` search haystack. Excludes the
# non-text bookkeeping keys added by this view (model_item, group_ids,
# detail_viewable) so a search never matches on object reprs or pks.
_SEARCHABLE_KEYS = (
    'name', 'display_name', 'description', 'version', 'data_format', 'resource_url',
    'model_years', 'weather_years', 'units', 'scenarios', 'location_type',
    'location_display', 'category', 'provider', 'data_description_name',
    'model_name', 'model_type',
)


class CatalogExamplesView(View):
    """Examples page for one catalog: one row per example dataset declared
    under any visible catalog_model's `pipes_collection_view ==
    'catalog_data_examples'` field (ADR 0028).

    Anonymous-reachable for public catalogs, same as CatalogBrowseView.
    Model visibility uses the Inventory semantics of ADR 0026
    (`curated_only=False, require_binding_for_uncurated=True`), with
    `require_approved_public` forcing anonymous visitors down to only
    curated-and-approved_public models (ADR 0023/0025). Scoping to this
    catalog is a post-hoc `.filter(catalogs=catalog)` — the
    require_binding_for_uncurated path refuses a `catalog=` kwarg — followed
    by a per-item check that an unbound viewer only sees items curated in
    THIS catalog, matching CatalogBrowseView's per-catalog rule.
    """

    def get(self, request, pk):
        catalog = get_object_or_404(get_visible_catalogs(request.user), pk=pk)
        is_public_view = not request.user.is_authenticated

        items = list(
            get_visible_catalog_items(
                request.user, 'catalog_model', curated_only=False,
                require_binding_for_uncurated=True, require_approved_public=is_public_view,
            )
            .filter(catalogs=catalog)
            .select_related('entity', 'entity_version')
        )
        items.sort(key=lambda i: ((i.entity_version.metadata.get('name') or '').lower(), i.pk))

        # Group membership within THIS catalog only, same grouped/ungrouped split
        # CatalogBrowseView uses.
        groups = list(
            CatalogGroup.objects.filter(catalog=catalog)
            .prefetch_related('items')
            .order_by('order', 'name')
        )
        item_group_ids = {}  # item.pk -> set of str(group.pk) / 'ungrouped'
        for group in groups:
            for gi in group.items.all():
                item_group_ids.setdefault(gi.pk, set()).add(str(group.pk))
        for item in items:
            if item.pk not in item_group_ids:
                item_group_ids[item.pk] = {UNGROUPED_FILTER_VALUE}

        # Per-family resolution, cached — both lookups load the family validator.
        family_cache = {}

        def _family_view(family):
            if family not in family_cache:
                family_cache[family] = (
                    get_catalog_schema_class(family, 'catalog_model'),
                    get_collection_view_extractor(family, COLLECTION_VIEW_NAME),
                )
            return family_cache[family]

        is_anonymous = is_public_view
        rows = []
        for item in items:
            schema_class, extractor = _family_view(item.entity.family)
            if schema_class is None or extractor is None:
                # e.g. default family — no extractor registered, zero rows.
                continue
            item_rows = walk_collection_view(
                schema_class, item.entity_version.metadata, COLLECTION_VIEW_NAME, extractor,
            )
            if not item_rows:
                continue

            # Per-catalog inclusion rule. get_visible_catalog_items' curated
            # half is catalog-agnostic ("curated in ANY catalog"), but this page
            # is scoped to ONE catalog, so — matching CatalogBrowseView's
            # _is_curated — a viewer with no RBAC binding on the item only sees
            # it when it is curated in THIS catalog (+ approved_public for
            # anonymous). A bound viewer keeps Inventory semantics (ADR 0026):
            # every item regardless of curation status. `role` is reused below
            # for detail_viewable.
            role = get_user_role_on_catalog_item(request.user, item)
            is_bound = request.user.is_superuser or role is not None
            if not is_bound:
                is_curated_here = item.curation_entries.filter(
                    catalog=catalog, status=CatalogCurationItem.Status.CURATED,
                ).exists()
                if not (is_curated_here and (not is_anonymous or item.approved_public)):
                    continue

            # Computed once per item, mirroring CatalogModelDetailView.get()'s
            # own access logic exactly (same as CatalogModelListView's Inventory
            # guard, ADR 0026): its curated_only=True fast path is "curated in
            # some catalog" (+ approved_public for anonymous); its fallback
            # requires superuser or role level >= 4. Every item here is already
            # in the detail view's curated_only=False visible set, so this flag
            # is True exactly when the detail page would render rather than 404.
            is_curated_and_reachable = item.curation_entries.filter(
                status=CatalogCurationItem.Status.CURATED,
            ).exists() and (not is_anonymous or item.approved_public)
            if is_curated_and_reachable or request.user.is_superuser:
                detail_viewable = True
            else:
                detail_viewable = role is not None and role.level >= 4

            meta = item.entity_version.metadata
            for row in item_rows:
                row.update({
                    'model_item': item,
                    'model_name': meta.get('name'),
                    'model_type': meta.get('type'),
                    'group_ids': item_group_ids.get(item.pk, set()),
                    'detail_viewable': detail_viewable,
                })
                rows.append(row)

        q = request.GET.get('q', '').strip()
        total_count = len(rows)

        # Facet options are computed from the full (unfiltered) row set so the
        # dropdown always offers every available choice, regardless of current selection.
        # Only non-empty strings are offered — a stale row carrying a list/None/
        # number must not make sorted() raise on a mixed-type set.
        def _distinct(key):
            return sorted({v for r in rows if isinstance(v := r.get(key), str) and v})

        location_type_options = _distinct('location_type')
        category_options = _distinct('category')
        provider_options = _distinct('provider')
        model_type_options = _distinct('model_type')
        # Only offer the Group facet when the catalog actually has groups defined.
        group_options = []
        if groups:
            group_options = [{'value': str(g.pk), 'label': g.name} for g in groups]
            if any(UNGROUPED_FILTER_VALUE in r['group_ids'] for r in rows):
                group_options.append({'value': UNGROUPED_FILTER_VALUE, 'label': 'Other Items'})

        selected_directions = set(request.GET.getlist('direction'))
        selected_location_types = set(request.GET.getlist('location_type'))
        selected_categories = set(request.GET.getlist('category'))
        selected_providers = set(request.GET.getlist('provider'))
        selected_model_types = set(request.GET.getlist('model_type'))
        selected_groups = set(request.GET.getlist('group'))
        selected_private = request.GET.get('private', '')
        if selected_private not in TRI_STATE_VALUES:
            selected_private = ''
        selected_nda = request.GET.get('NDA', '')
        if selected_nda not in TRI_STATE_VALUES:
            selected_nda = ''

        if q:
            q_lower = q.lower()

            def _matches_q(row):
                haystack = ' '.join(
                    str(row.get(k)) for k in _SEARCHABLE_KEYS if row.get(k) not in (None, '', [])
                )
                return q_lower in haystack.lower()
        else:
            def _matches_q(row):
                return True

        def _matches_tri_state(value, selected):
            # 'no' matches both explicit False and unset — the template renders
            # them identically (no badge), so the facet treats them the same too.
            if selected == 'yes':
                return value is True
            if selected == 'no':
                return value is not True
            return True

        def _in(value, selected):
            # Selected values are always strings; a stale non-string (e.g. a
            # list, which is unhashable) can never match and must not raise.
            return isinstance(value, str) and value in selected

        def _matches_facets(row):
            if selected_directions and not _in(row.get('direction'), selected_directions):
                return False
            if selected_location_types and not _in(row.get('location_type'), selected_location_types):
                return False
            if selected_categories and not _in(row.get('category'), selected_categories):
                return False
            if selected_providers and not _in(row.get('provider'), selected_providers):
                return False
            if selected_model_types and not _in(row.get('model_type'), selected_model_types):
                return False
            if selected_groups and not (row['group_ids'] & selected_groups):
                return False
            if not _matches_tri_state(row.get('private'), selected_private):
                return False
            if not _matches_tri_state(row.get('NDA'), selected_nda):
                return False
            return True

        def _matches(row):
            return _matches_q(row) and _matches_facets(row)

        filtered_rows = [r for r in rows if _matches(r)]

        active_filter_count = (
            len(selected_directions) + len(selected_location_types) + len(selected_categories)
            + len(selected_providers) + len(selected_model_types) + len(selected_groups)
            + (1 if selected_private else 0) + (1 if selected_nda else 0)
        )
        has_active_filters = active_filter_count > 0

        # Precompute querystring helpers for links that must preserve current filter/search state.
        base_params = [('q', q)] if q else []
        base_params += [('direction', v) for v in sorted(selected_directions)]
        base_params += [('location_type', v) for v in sorted(selected_location_types)]
        base_params += [('category', v) for v in sorted(selected_categories)]
        base_params += [('provider', v) for v in sorted(selected_providers)]
        base_params += [('model_type', v) for v in sorted(selected_model_types)]
        base_params += [('group', v) for v in sorted(selected_groups)]
        if selected_private:
            base_params.append(('private', selected_private))
        if selected_nda:
            base_params.append(('NDA', selected_nda))

        def _qs(drop=None):
            params = [p for p in base_params if p != drop] if drop else list(base_params)
            return urlencode(params)

        active_filters = []
        for v in sorted(selected_directions):
            label = {'input': 'Input', 'output': 'Output'}.get(v, v)
            active_filters.append({'label': label, 'remove_qs': _qs(drop=('direction', v))})
        for v in sorted(selected_location_types):
            active_filters.append({'label': v, 'remove_qs': _qs(drop=('location_type', v))})
        for v in sorted(selected_categories):
            active_filters.append({'label': v, 'remove_qs': _qs(drop=('category', v))})
        for v in sorted(selected_providers):
            active_filters.append({'label': v, 'remove_qs': _qs(drop=('provider', v))})
        for v in sorted(selected_model_types):
            active_filters.append({'label': v, 'remove_qs': _qs(drop=('model_type', v))})
        for v in sorted(selected_groups):
            label = next((g['label'] for g in group_options if g['value'] == v), v)
            active_filters.append({'label': label, 'remove_qs': _qs(drop=('group', v))})
        if selected_private:
            active_filters.append({
                'label': f'Private: {selected_private.capitalize()}',
                'remove_qs': _qs(drop=('private', selected_private)),
            })
        if selected_nda:
            active_filters.append({
                'label': f'NDA: {selected_nda.capitalize()}',
                'remove_qs': _qs(drop=('NDA', selected_nda)),
            })

        clear_filters_qs = urlencode([('q', q)] if q else [])

        return render(request, 'catalog-examples.html', {
            'catalog': catalog,
            'rows': filtered_rows,
            'q': q,
            'location_type_options': location_type_options,
            'category_options': category_options,
            'provider_options': provider_options,
            'model_type_options': model_type_options,
            'group_options': group_options,
            'selected_directions': selected_directions,
            'selected_location_types': selected_location_types,
            'selected_categories': selected_categories,
            'selected_providers': selected_providers,
            'selected_model_types': selected_model_types,
            'selected_groups': selected_groups,
            'selected_private': selected_private,
            'selected_nda': selected_nda,
            'has_active_filters': has_active_filters,
            'active_filter_count': active_filter_count,
            'active_filters': active_filters,
            'clear_filters_qs': clear_filters_qs,
            'total_count': total_count,
            'filtered_count': len(filtered_rows),
            'right_sidebar_hidden': True,
            'left_sidebar_hidden': is_public_view,
            'is_public_view': is_public_view,
        })
