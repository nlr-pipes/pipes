from pipes.catalog.utils import get_visible_catalog_items


def search_catalog(user, query="", kind="catalog_model"):
    """Return curated catalog items of the given kind accessible to user."""
    items = get_visible_catalog_items(user, kind, curated_only=True)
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
        lines.append(f"- {e.name} (status={item.status}, pk={item.pk}) — {url}")
    return "\n".join(lines)
