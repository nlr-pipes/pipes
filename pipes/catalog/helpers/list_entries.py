"""Row building for the Models / Datasets list pages (ADR 0029 §9).

Logged-in viewers get one row per master with a status chip per visible catalog
copy; anonymous visitors get one row per public catalog copy. Metadata shown and
searched is the master's (for Entity-bound viewers) or a visible copy's *live*
metadata. Pending content never reaches these rows.
"""
from django.urls import reverse

from pipes.catalog.helpers.visibility import (
    bound_entity_ids, catalog_chips_by_entity, live_items, visible_masters,
)
from pipes.domain.models import EntityVersion

URL_NAMES = {
    'catalog_model': ('mycatalog_model_master', 'mycatalog_model_detail'),
    'catalog_dataset': ('mycatalog_dataset_master', 'mycatalog_dataset_detail'),
}


def _anonymous_entries(user, kind):
    entries = list(live_items(user, kind).select_related('catalog', 'entity'))
    detail_name = URL_NAMES[kind][1]
    for entry in entries:
        entry.meta = entry.live_metadata or {}
        entry.display_name = entry.meta.get('display_name') or entry.meta.get('name') or entry.entity.name
        entry.link_url = reverse(detail_name, args=[entry.pk])
        entry.chips = []
    return entries


def _logged_in_entries(user, kind):
    master_name, detail_name = URL_NAMES[kind]
    entities = list(visible_masters(user, kind))
    entity_ids = [e.pk for e in entities]
    chips_by_entity = catalog_chips_by_entity(entities, user)
    current_versions = list(
        EntityVersion.objects.filter(entity_id__in=entity_ids, is_current=True))
    master_meta = {v.entity_id: v.metadata for v in current_versions}
    master_logo = {v.entity_id: (v.logo or None) for v in current_versions}
    bound = (
        set(entity_ids) if user.is_superuser else bound_entity_ids(user, entity_ids)
    )
    live_by_entity = {}
    logo_by_entity = {}
    for it in live_items(user, kind).filter(entity_id__in=entity_ids).select_related('catalog') \
            .order_by('catalog__name', 'pk'):
        if it.entity_id not in live_by_entity:
            live_by_entity[it.entity_id] = it.live_metadata
            logo_by_entity[it.entity_id] = it.logo or None

    for entity in entities:
        chips = chips_by_entity.get(entity.pk, [])
        if entity.pk in bound:
            meta = master_meta.get(entity.pk) or {}
            entity.link_url = reverse(master_name, args=[entity.pk])
        else:
            meta = live_by_entity.get(entity.pk) or {}
            if len(chips) == 1:
                entity.link_url = reverse(detail_name, args=[chips[0]['item_id']])
            else:
                entity.link_url = reverse(master_name, args=[entity.pk])
        entity.meta = meta
        entity.display_name = meta.get('display_name') or meta.get('name') or entity.name
        entity.chips = chips
        # A catalog copy's logo, else (for a viewer bound to the master) the master's own image.
        entity.logo = logo_by_entity.get(entity.pk) or (
            master_logo.get(entity.pk) if entity.pk in bound else None)
        entity.approved_public = any(c['approved_public'] for c in chips)
    return entities


PAGE_SIZE = 25
DEFAULT_SORT = ('created', 'desc')


def _sort_keys(filter_key):
    """Sortable columns: name, the page's filter column, version, public, created."""
    def text(value):
        return str(value or '').lower()
    return {
        'name': lambda e: text(e.display_name),
        'type': lambda e: text(e.meta.get(filter_key)),
        'version': lambda e: text(e.meta.get('version')),
        'public': lambda e: bool(getattr(e, 'approved_public', False)),
        'created': lambda e: e.created_at,
    }


def parse_sort(params):
    """(sort, direction) from the query string; anything unknown falls back to newest first."""
    sort = params.get('sort', '')
    direction = params.get('dir', '')
    if sort not in ('name', 'type', 'version', 'public', 'created') or direction not in ('asc', 'desc'):
        return DEFAULT_SORT
    return sort, direction


def sort_entries(entries, filter_key, sort, direction):
    """Sort by the chosen column; ties break on name so the order is stable."""
    key = _sort_keys(filter_key)[sort]
    by_name = sorted(entries, key=lambda e: (e.display_name or '').lower())
    return sorted(by_name, key=key, reverse=(direction == 'desc'))


def sort_links(params, sort, direction, keys):
    """Per sortable column: the link that sorts by it (a second click flips the direction) and
    the arrow state. `params` is the current query as a dict; the page number is dropped."""
    from urllib.parse import urlencode
    base = {k: v for k, v in params.items() if k not in ('sort', 'dir', 'page') and v}
    links = {}
    for key in keys:
        is_current = key == sort
        next_dir = ('asc' if direction == 'desc' else 'desc') if is_current else (
            'desc' if key in ('created', 'public') else 'asc')
        links[key] = {
            'url': '?' + urlencode({**base, 'sort': key, 'dir': next_dir}),
            'active': is_current,
            'direction': direction if is_current else '',
        }
    return links


def paginate(entries, params, page_param='page', page_size=PAGE_SIZE):
    """One page of `entries` plus the links the pagination partial renders.
    A bad or out-of-range page number gives the nearest valid page."""
    from urllib.parse import urlencode
    total = len(entries)
    pages = max(1, -(-total // page_size))
    try:
        number = int(params.get(page_param, 1))
    except (TypeError, ValueError):
        number = 1
    number = min(max(number, 1), pages)
    base = {k: v for k, v in params.items() if k != page_param and v}

    def url(n):
        return '?' + urlencode({**base, page_param: n})

    shown = [n for n in range(1, pages + 1) if n in (1, pages) or abs(n - number) <= 2]
    links, last = [], 0
    for n in shown:
        if n - last > 1:
            links.append({'gap': True})
        links.append({'number': n, 'url': url(n), 'current': n == number})
        last = n
    start = (number - 1) * page_size
    return {
        'items': entries[start:start + page_size],
        'number': number,
        'pages': pages,
        'total': total,
        'first': start + 1 if total else 0,
        'last': min(start + page_size, total),
        'links': links,
        'prev_url': url(number - 1) if number > 1 else '',
        'next_url': url(number + 1) if number < pages else '',
    }


def build_list_entries(user, kind, filter_key, active_filter, q, sort=None, direction=None):
    """Return (entries, all_filter_values, total_count). `filter_key` is the
    metadata key behind the page's filter pills ('type' or 'data_format').
    Entries are sorted by `sort`/`direction` (default: newest first)."""
    entries = (
        _logged_in_entries(user, kind) if user.is_authenticated
        else _anonymous_entries(user, kind)
    )
    all_values = sorted({e.meta.get(filter_key) for e in entries if e.meta.get(filter_key)},
                        key=lambda v: (str(v).lower(), str(v)))
    total_count = len(entries)
    if active_filter:
        entries = [e for e in entries if e.meta.get(filter_key) == active_filter]
    if q:
        q_lower = q.lower()
        entries = [e for e in entries if q_lower in str(e.meta).lower()]
    sort, direction = (sort, direction) if sort and direction else DEFAULT_SORT
    entries = sort_entries(entries, filter_key, sort, direction)
    return entries, all_values, total_count
