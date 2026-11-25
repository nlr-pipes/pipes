from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()

# JSON metadata can nest arbitrarily deep (e.g. requirements.temporal[].misc); this bounds
# recursion so a pathological config submission can't blow the stack.
_MAX_DEPTH = 6


def _is_scalar(value):
    return not isinstance(value, (dict, list, tuple))


def _render_scalar(value):
    if value is None or value == '':
        return '<span class="text-muted">—</span>'
    if isinstance(value, bool):
        css = 'text-bg-success' if value else 'text-bg-secondary'
        label = 'Yes' if value else 'No'
        return f'<span class="badge {css}" style="font-size:0.65rem;">{label}</span>'
    text = escape(value)
    if isinstance(value, str) and value.startswith(('http://', 'https://')):
        return f'<a href="{text}" target="_blank" rel="noopener">{text}</a>'
    return text


def _render_scalar_list(items):
    lis = ''.join(f'<li>{_render_scalar(item)}</li>' for item in items)
    return f'<ul class="mb-0 ps-3">{lis}</ul>'


def _render_dict(data, depth):
    rows = ''
    for key, value in data.items():
        if value in (None, '', [], {}):
            continue
        rows += (
            '<div class="d-flex py-1 border-bottom border-light-subtle" style="font-size:0.82rem;">'
            f'<div class="text-muted flex-shrink-0" style="width:140px;">{escape(_pretty_key(key))}</div>'
            f'<div class="flex-grow-1">{_render_value(value, depth + 1)}</div>'
            '</div>'
        )
    if not rows:
        return '<span class="text-muted">—</span>'
    return f'<div class="nested-meta-block">{rows}</div>'


def _render_dict_list(items, depth):
    cards = ''
    for idx, item in enumerate(items, start=1):
        if item.get('name'):
            title = item['name']
            body = {k: v for k, v in item.items() if k != 'name'}
        elif item.get('first_name') or item.get('last_name'):
            # Person-shaped item (e.g. an author/team member) with no 'name'
            # field of its own — title from first/last name instead of a
            # generic "Item N".
            title = ' '.join(filter(None, [item.get('first_name'), item.get('last_name')]))
            body = {k: v for k, v in item.items() if k not in ('first_name', 'last_name')}
        else:
            title = f'Item {idx}'
            body = item
        cards += (
            '<div class="border rounded p-2 mb-2" style="background-color:#f8f9fa;">'
            f'<div class="fw-semibold small mb-1">{escape(title)}</div>'
            f'{_render_dict(body, depth + 1)}'
            '</div>'
        )
    return cards


def _render_value(value, depth=0):
    if depth > _MAX_DEPTH:
        return escape(str(value))
    if isinstance(value, dict):
        return _render_dict(value, depth)
    if isinstance(value, (list, tuple)):
        if not value:
            return '<span class="text-muted">—</span>'
        if all(isinstance(item, dict) for item in value):
            return _render_dict_list(value, depth)
        if all(_is_scalar(item) for item in value):
            return _render_scalar_list(value)
        return ''.join(f'<div class="mb-1">{_render_value(item, depth + 1)}</div>' for item in value)
    return _render_scalar(value)


def _pretty_key(key):
    return str(key).replace('_', ' ').strip().title()


@register.filter(name='nested_value')
def nested_value(value):
    """Render an arbitrarily nested JSON-ish metadata value (dict/list/scalar) as readable HTML."""
    return mark_safe(_render_value(value))


@register.filter(name='pretty_key')
def pretty_key(key):
    """Turn a snake_case metadata key into a display label, e.g. 'weather_years' -> 'Weather Years'."""
    return _pretty_key(key)


@register.filter(name='is_list')
def is_list(value):
    """True if value is a list/tuple — lets a template branch on a field whose shape
    varies by family (e.g. catalog_model.description is str under default, list[str] under ifac)."""
    return isinstance(value, (list, tuple))


@register.filter(name='to_display_text')
def to_display_text(value):
    """Collapse a str-or-list-of-str metadata field (e.g. catalog_model.description,
    str under default family / list[str] under ifac) into a single display string."""
    if isinstance(value, (list, tuple)):
        return ' '.join(str(v) for v in value if v)
    return value


@register.filter(name='dict_get')
def dict_get(mapping, key):
    """Look up `key` in `mapping`, for templates (no subscript syntax with a
    variable key)."""
    if mapping is None:
        return None
    return mapping.get(key)


