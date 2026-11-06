from pipes.catalog.helpers.utils import get_visible_catalog_items


def search_catalog(user, query="", kind="catalog_model", family='default'):
    """Return curated catalog items of the given kind and family accessible to user."""
    items = get_visible_catalog_items(user, kind, curated_only=True)
    items = [i for i in items if i.entity.family == family]
    if query:
        items = [
            i for i in items
            if query.lower() in (i.entity.name or '').lower()
            or query.lower() in str(i.entity_version.metadata).lower()
        ]
    if not items:
        return f"No {kind.replace('_', ' ')} catalog items found."
    lines = []
    for item in items[:20]:
        e = item.entity
        url = f"/catalog/{'models' if kind == 'catalog_model' else 'datasets'}/{item.pk}/"
        lines.append(f"- {e.name} — {url}")
    return "\n".join(lines)
