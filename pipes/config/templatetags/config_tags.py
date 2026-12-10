from django import template

register = template.Library()


@register.filter
def kind_label(kind, kind_labels_singular):
    """Return the singular kind label from kind_labels_singular dict, falling back to the kind string."""
    if not kind:
        return ''
    if isinstance(kind_labels_singular, dict):
        return kind_labels_singular.get(kind, kind.replace('_', ' ').title())
    return kind.replace('_', ' ').title()


@register.filter
def kind_label_plural(kind, kind_labels):
    """Return the plural kind label from the kind_labels dict, falling back to the kind string plus 's'."""
    if not kind:
        return ''
    if isinstance(kind_labels, dict) and kind_labels.get(kind):
        return kind_labels[kind]
    return kind.replace('_', ' ').title() + 's'
