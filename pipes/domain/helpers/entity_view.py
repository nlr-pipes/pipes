"""Read-only display model for an entity's metadata.

``build_view_sections`` is a Python port of ``buildViewModel`` in
``reactflow/src/common/panelLogic.js`` and returns the same shape, so the server-rendered detail
pages and the pipeline panel show the same sections:

* scalar fields (text, textarea, number, date, checkbox, select) go into the ``overview`` in schema order;
* every other field becomes one section: ``group`` -> pairs (no count badge), ``rows`` -> table,
  ``list`` -> list, ``dict``/``json``/``readonly`` -> pairs, list or text from the stored value;
* nothing is truncated, and a section with more than ``COLLAPSE_ABOVE`` items starts collapsed;
* every label is derived from the field NAME (``scheduled_start`` -> ``Scheduled start``), never from
  the schema title, so the display reads the same whatever title a schema author chose.

The input is the list of dicts produced by ``entity_form.fields_to_dicts``.
"""

import re

from pipes.domain.helpers.entity_form import (
    build_entity_form_fields,
    date_text,
    fields_to_dicts,
)
from pipes.domain.helpers.entity_update import schema_class_for, strip_ui_keys

EMPTY = '—'
SCALAR_WIDGETS = frozenset({'text', 'textarea', 'number', 'date', 'checkbox', 'select'})
COLLAPSE_ABOVE = 5


def _is_empty(value):
    return value is None or (isinstance(value, str) and value == '')


_URL = re.compile(r'https?://\S+', re.IGNORECASE)


def humanize_name(name, fallback=''):
    """``scheduled_start`` -> ``Scheduled start``: underscores become spaces, the first letter is upper-cased."""
    text = str(name).replace('_', ' ').strip() if name else ''
    return text[:1].upper() + text[1:] if text else fallback


def _label(field):
    return humanize_name(field.get('name'), field.get('label') or '')


def link_target(text):
    """``text`` trimmed when it is a single http(s) URL, else ``''``; no other scheme is ever linked."""
    if not isinstance(text, str):
        return ''
    trimmed = text.strip()
    return trimmed if _URL.fullmatch(trimmed) else ''


def _text(value):
    """``String(value)`` as JavaScript prints a number, and readable text for a value a scalar field cannot hold."""
    if isinstance(value, bool):
        return 'Yes' if value else 'No'
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (list, tuple)):
        return ', '.join(_text(item) for item in value)
    if isinstance(value, dict):
        return ', '.join(f'{key}: {_text(item)}' for key, item in value.items())
    return str(value)


def format_scalar(field):
    if not field or _is_empty(field.get('value')):
        return EMPTY
    widget = field.get('widget')
    value = field['value']
    display = field.get('display')
    if widget == 'checkbox':
        return 'Yes' if value else 'No'
    if isinstance(value, (bool, list, tuple, dict)):
        # Not what the schema allows: show it readably, not as the form's Python repr.
        return _text(value)
    if widget == 'date':
        # A midnight timestamp reads as the bare date; any other text is shown whole.
        return date_text(value) if isinstance(value, str) else _text(value)
    return _text(value) if _is_empty(display) else str(display)


def _format_value(value):
    """Recursively format a raw stored value (dict/json/readonly content)."""
    if _is_empty(value):
        return EMPTY
    if isinstance(value, bool):
        return 'Yes' if value else 'No'
    if isinstance(value, list):
        return ', '.join(_format_value(item) for item in value) if value else EMPTY
    if isinstance(value, dict):
        if not value:
            return EMPTY
        return '\n'.join(f'{key}: {_format_value(item)}' for key, item in value.items())
    return _text(value)


def _list_items(value):
    return [_format_value(item) for item in value] if isinstance(value, list) else []


def _lines_or_empty(lines):
    return '\n'.join(lines) if lines else EMPTY


def _labelled_line(field):
    return f'{_label(field)}: {_field_text(field)}'


def _field_text(field):
    """Text for one field as a pair value or table cell; nested groups/rows become `label: value` lines."""
    widget = field.get('widget')
    if widget == 'group':
        return _lines_or_empty([_labelled_line(child) for child in field.get('children') or []])
    if widget == 'rows':
        return _lines_or_empty(
            [', '.join(_labelled_line(cell) for cell in row) for row in field.get('rows') or []]
        )
    if widget == 'list':
        return ', '.join(_list_items(field.get('value'))) or EMPTY
    if widget in ('dict', 'json', 'readonly'):
        return _format_value(field.get('value'))
    return format_scalar(field)


def _group_pairs(children, prefix=''):
    """Flatten a group's children into pairs; a nested group is flattened as `Parent: Child`."""
    pairs = []
    for child in children or []:
        label = f'{prefix}{_label(child)}'
        if child.get('widget') == 'group':
            pairs.extend(_group_pairs(child.get('children'), f'{label}: '))
        else:
            pairs.append({'label': label, 'text': _field_text(child)})
    return pairs


def _make_section(field, kind, count, **extra):
    return {
        'key': field.get('name'),
        'label': _label(field),
        'kind': kind,
        **extra,
        'count': count,
        'collapsed': count > COLLAPSE_ABOVE,
    }


def _build_section(field):
    widget = field.get('widget')
    if widget == 'group':
        pairs = _group_pairs(field.get('children'))
        # One nested object, not a collection: its field count is not an item count, so no badge.
        return _make_section(field, 'pairs', len(pairs), pairs=pairs, showCount=False)
    if widget == 'rows':
        row_fields = field.get('rows') or []
        rows = [[_field_text(cell) for cell in row] for row in row_fields]
        header = field.get('children') or (row_fields[0] if row_fields else [])
        return _make_section(field, 'table', len(rows), columns=[_label(c) for c in header], rows=rows)
    if widget == 'list':
        items = _list_items(field.get('value'))
        return _make_section(field, 'list', len(items), items=items)
    # dict | json | readonly: the raw stored value, shown in full.
    value = field.get('value')
    if isinstance(value, list):
        items = _list_items(value)
        return _make_section(field, 'list', len(items), items=items)
    if isinstance(value, dict):
        pairs = [{'label': key, 'text': _format_value(item)} for key, item in value.items()]
        return _make_section(field, 'pairs', len(pairs), pairs=pairs)
    return _make_section(field, 'text', 0 if _is_empty(value) else 1, text=_format_value(value))


def build_view_sections(fields):
    """``{'overview': [{'label', 'text'}], 'sections': [...]}`` for a list of field descriptors."""
    overview = []
    sections = []
    for field in fields or []:
        if field.get('widget') in SCALAR_WIDGETS:
            overview.append({'label': _label(field), 'text': format_scalar(field)})
        else:
            sections.append(_build_section(field))
    return {'overview': overview, 'sections': sections}


def entity_view_context(entity):
    """The display model of ``entity``'s current metadata, or ``None`` when its kind has no schema."""
    schema_class = schema_class_for(entity)
    if schema_class is None:
        return None
    version = entity.current_version
    metadata = strip_ui_keys(version.metadata if version else {})
    return build_view_sections(fields_to_dicts(build_entity_form_fields(metadata, schema_class)))
