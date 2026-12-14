"""Read-only catalog tools for the assistant (ADR 0029, ADR 0017).

Rows come only from the catalog visibility helpers, which apply the same rules as
the Browse and item pages:

* `live_items` — live copies in catalogs the viewer can see (an anonymous viewer:
  public catalogs, approved for public only);
* `status_visible_items` — those plus, for a viewer bound to the catalog, items with
  no live copy yet, shown as a status only;
* `can_see_pending` — pending (unpublished) content, shown only to a Curator or
  Admin at the item's scope, and never searched.
"""
from django.db.models import Q
from django.urls import reverse

from pipes.assistant.helpers.format import cap, fmt_metadata, link
from pipes.catalog.helpers.utils import get_visible_catalogs
from pipes.catalog.helpers.visibility import can_see_pending, live_items, status_visible_items
from pipes.catalog.models import CatalogItemStatus

SEARCH_LIMIT = 20

_DETAIL_URL = {
    'catalog_model': 'mycatalog_model_detail',
    'catalog_dataset': 'mycatalog_dataset_detail',
}


def _status_label(status):
    try:
        return CatalogItemStatus(status).label
    except ValueError:
        return str(status)


def _item_url(item):
    return reverse(_DETAIL_URL[item.entity.kind], kwargs={'pk': item.pk})


def _live_name(item):
    meta = item.live_metadata or {}
    return meta.get('display_name') or meta.get('name') or item.entity.name


def _status_text(user, item):
    """Status of the version the viewer sees, plus the facts the item page shows."""
    parts = [_status_label(item.display_status)]
    if item.has_live and item.approved_public:
        parts.append('Approved Public')
    # An update under review is shown only to those who may see pending content.
    if item.pending_update_status and can_see_pending(user, item):
        parts.append(f'pending update: {_status_label(item.pending_update_status)}')
    return ' · '.join(parts)


def _describe(user, item):
    if not item.has_live:
        # No live copy: the viewer is bound to the catalog and sees the status only.
        return (
            f'- {link(_item_url(item), item.entity.name)} (catalog: {item.catalog.name}) — '
            f'{_status_label(item.status)} (status only, not published yet)'
        )
    version = f', version {item.version_name}' if item.version_name else ''
    return (
        f'- {link(_item_url(item), _live_name(item))} (catalog: {item.catalog.name}{version}) — '
        f'{_status_text(user, item)}'
    )


def _kind_noun(kind):
    return kind.replace('_', ' ')


def search_catalog(user, query="", kind="catalog_model", family='default'):
    """List catalog copies of one kind and family the viewer may see.

    A search matches live metadata only. Without a query the list also holds the
    status-only rows of catalogs the viewer is bound to."""
    if kind not in _DETAIL_URL:
        return f"Unsupported catalog kind '{kind}'."
    query = (query or '').strip()
    if query:
        qs = live_items(user, kind).filter(live_metadata__icontains=query)
    else:
        qs = status_visible_items(user, kind)
    items = list(
        qs.filter(entity__family=family)
        .select_related('entity', 'catalog')
        .order_by('catalog__name', 'entity__name', 'pk')[:SEARCH_LIMIT]
    )
    if not items:
        return f"No {_kind_noun(kind)} catalog items found."
    return "\n".join(_describe(user, item) for item in items)


def get_catalog_item_detail(user, name_or_pk, kind="catalog_model", family='default'):
    """Details of one catalog copy: live metadata, status, catalog, group and approval.

    The pending version is added only for a viewer who may see it."""
    if kind not in _DETAIL_URL:
        return f"Unsupported catalog kind '{kind}'."
    base = status_visible_items(user, kind).filter(entity__family=family).select_related(
        'entity', 'catalog', 'group')
    text = str(name_or_pk or '').strip()
    try:
        matches = list(base.filter(pk=int(text)))
    except ValueError:
        matches = list(
            live_items(user, kind).filter(entity__family=family, live_metadata__name__icontains=text)
            .select_related('entity', 'catalog', 'group').order_by('catalog__name', 'pk')[:10]
        ) if text else []
        if not matches and text:
            # A name never matches a row without a live copy except by its own name.
            matches = list(
                base.filter(live_metadata__isnull=True, entity__name__icontains=text)
                .order_by('catalog__name', 'pk')[:10]
            )
    if not matches:
        return f"Catalog item '{name_or_pk}' not found or not accessible."
    if len(matches) > 1:
        lines = ['Several catalog items match; ask about one of them:']
        lines.extend(_describe(user, m) for m in matches)
        return cap("\n".join(lines))

    item = matches[0]
    lines = [_describe(user, item)[2:]]
    lines.append(f"Catalog: {link(reverse('catalog_browse', kwargs={'pk': item.catalog_id}), item.catalog.name)}")
    if item.group_id:
        lines.append(f'Group: {item.group.name}')
    if item.has_live:
        body = fmt_metadata(item.live_metadata)
        if body:
            lines.append('\nCurated (live) metadata:')
            lines.extend(f'  {line}' for line in body.splitlines())
    if item.has_pending and can_see_pending(user, item):
        body = fmt_metadata(item.pending_metadata)
        if body:
            lines.append(f'\nPending version ({_status_label(item.status)}):')
            lines.extend(f'  {line}' for line in body.splitlines())
    return cap("\n".join(lines))


def search_catalogs(user, query=""):
    """List the catalogs the viewer can open, with how many live items they can see in each."""
    qs = get_visible_catalogs(user)
    query = (query or '').strip()
    if query:
        qs = qs.filter(Q(name__icontains=query) | Q(description__icontains=query))
    catalogs = list(qs.order_by('name', 'pk')[:SEARCH_LIMIT])
    if not catalogs:
        return "No accessible catalogs found."
    lines = []
    for catalog in catalogs:
        url = reverse('catalog_browse', kwargs={'pk': catalog.pk})
        visibility = 'Public' if catalog.is_public else 'Private'
        models = live_items(user, 'catalog_model', catalog).count()
        datasets = live_items(user, 'catalog_dataset', catalog).count()
        entry = f'- {link(url, catalog.name)} ({visibility}; {models} models, {datasets} datasets)'
        if catalog.description:
            entry += f': {catalog.description}'
        lines.append(entry)
    return "\n".join(lines)
