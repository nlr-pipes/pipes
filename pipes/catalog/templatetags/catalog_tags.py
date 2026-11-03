from django import template

from pipes.family.utils import get_kind_label

register = template.Library()


@register.filter
def item_kind_label(item, plural=False):
    """Family-aware kind label for one CatalogItem, resolved from the item's
    own entity.family/entity.kind — correct regardless of the viewer's
    session (active_family_context never populates for an anonymous
    request, and a single catalog/browse page can list items from several
    families at once, so there is no one session-level family to fall back
    to)."""
    entity = item.entity
    return get_kind_label(entity.family, entity.kind, plural=plural)
