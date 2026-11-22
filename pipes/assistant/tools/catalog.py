from django.urls import reverse

from pipes.catalog.helpers.visibility import live_items


def search_catalog(user, query="", kind="catalog_model", family='default'):
    """Return live catalog copies of the given kind and family the user can see.

    Reads `live_metadata` only; pending text is never returned."""
    items = [i for i in live_items(user, kind).select_related('entity', 'catalog')
             if i.entity.family == family]
    if query:
        q = query.lower()
        items = [
            i for i in items
            if q in (i.entity.name or '').lower() or q in str(i.live_metadata).lower()
        ]
    if not items:
        return f"No {kind.replace('_', ' ')} catalog items found."
    url_name = 'mycatalog_model_detail' if kind == 'catalog_model' else 'mycatalog_dataset_detail'
    lines = []
    for item in items[:20]:
        meta = item.live_metadata or {}
        name = meta.get('display_name') or meta.get('name') or item.entity.name
        url = reverse(url_name, kwargs={'pk': item.pk})
        lines.append(f"- {name} (catalog: {item.catalog.name}) — {url}")
    return "\n".join(lines)
