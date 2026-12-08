from django import template

from pipes.catalog.models import CatalogItem, CatalogItemStatus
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


_STATUS_BADGE = {
    CatalogItemStatus.CURATION_REQUIRED: 'k-status-required',
    CatalogItemStatus.IN_CURATION: 'k-status-in-curation',
    CatalogItemStatus.VERSION_CURATED: 'k-status-curated',
}


@register.filter
def status_label(value):
    try:
        return CatalogItemStatus(value).label
    except ValueError:
        return value


@register.filter
def status_badge_class(value):
    return _STATUS_BADGE.get(value, 'k-status-required')


@register.filter
def history_lines(note):
    """Non-empty history lines, newest first."""
    return [ln for ln in reversed((note or '').splitlines()) if ln.strip()]


@register.inclusion_tag('partials/logo-or-icon.html')
def logo_or_icon(logo, icon_class, alt=''):
    """A logo image when `logo` is set, else the default Font Awesome icon."""
    return {'logo': logo or None, 'icon_class': icon_class, 'alt': alt}
