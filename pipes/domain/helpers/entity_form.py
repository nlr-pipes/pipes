"""Schema-driven edit form for project-hierarchy entity metadata.

``build_entity_form_fields`` turns a stored metadata dict plus a Pydantic schema
class into a list of ``FormField`` descriptors a template can render.
``read_entity_form_submission`` does the reverse: it reads a POST back into a
metadata dict, starting from a copy of the stored metadata so that an untouched
submit round-trips to an equal dict (unknown keys survive, absent optional keys
stay absent, stored nulls stay null).
"""

import json
import math
import re
import types
import typing
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, EmailStr

ROW_INDEX_PLACEHOLDER = '__INDEX__'

# Top-level fields of a kind that no update can change (ADR 0038 §4): the form shows them read-only
# and keeps their stored value. A model run's `version`, `config` and `env_deps` describe how the run
# was made, so the update rules refuse any change at every stage.
LOCKED_FORM_FIELDS = {
    'model_run': frozenset({'version', 'config', 'env_deps'}),
}
LOCKED_NOTES = {
    'model_run': 'Cannot be edited on a model run; create a new model run instead.',
}

_MISSING = object()
# A date, optionally followed by a midnight time: shown (and compared) as the bare date.
_MIDNIGHT_DATE = re.compile(
    r'^(\d{4}-\d{2}-\d{2})(?:[T ]00:00(?::00(?:\.0+)?)?(?:Z|[+-]00:?00)?)?$'
)


@dataclass
class FormField:
    name: str
    label: str
    post_name: str
    # text | textarea | number | checkbox | date | select | json | list | dict | group | rows | readonly
    # ``json`` is an ``Any`` field whose stored value is a list, dict, number or bool.
    # ``list`` is a list of str/int/float, one item per line in a textarea.
    # ``dict`` is a plain dict field, JSON in a textarea.
    # ``select`` is a string-valued ``Enum`` field; ``choices`` holds its values.
    widget: str
    value: Any = None
    display: str = ''
    required: bool = False
    help: str = ''
    # Sub-fields of a ``group``, or the blank template row of a ``rows`` field.
    children: list['FormField'] = field(default_factory=list)
    # Existing rows of a ``rows`` field; each row is a list of FormField.
    rows: list[list['FormField']] = field(default_factory=list)
    # The allowed values of a ``select`` in declaration order; empty for every other widget.
    choices: list[str] = field(default_factory=list)
    # True when the schema annotation is ``Optional``: a blank is then a legitimate value.
    optional: bool = False
    # Why a ``readonly`` field is locked for this kind; empty for any other readonly field.
    locked_note: str = ''


def field_to_dict(f: FormField) -> dict:
    """A JSON-serialisable descriptor of ``f``; the missing-value sentinel becomes ``None``."""
    return {
        'name': f.name,
        'label': f.label,
        'widget': f.widget,
        'value': None if f.value is _MISSING else f.value,
        'display': f.display,
        'required': f.required,
        'help': f.help,
        'children': [field_to_dict(child) for child in f.children],
        'rows': [[field_to_dict(cell) for cell in row] for row in f.rows],
        'choices': list(f.choices),
    }


def fields_to_dicts(fields: list[FormField]) -> list[dict]:
    return [field_to_dict(f) for f in fields]


def _unwrap_optional(annotation):
    """Return ``(inner_annotation, is_optional)``; a multi-member union is returned as is."""
    origin = typing.get_origin(annotation)
    if origin is typing.Union or origin is types.UnionType:
        args = typing.get_args(annotation)
        non_none = [a for a in args if a is not type(None)]
        optional = len(non_none) != len(args)
        if len(non_none) == 1:
            return non_none[0], optional
        return annotation, optional
    return annotation, False


def _is_string_enum(annotation):
    return (
        isinstance(annotation, type)
        and issubclass(annotation, Enum)
        and len(annotation) > 0
        and all(isinstance(member.value, str) for member in annotation)
    )


def _is_model(annotation):
    return isinstance(annotation, type) and issubclass(annotation, BaseModel)


_LIST_ITEM_TYPES = (str, int, float)


def _is_scalar_item(item, item_type):
    """True when ``item`` is a single-line value the list widget can show and re-read.

    A numeric list also accepts a single-line string: that is the raw text a typo left behind,
    kept so the user can correct it.
    """
    if isinstance(item, str):
        return '\n' not in item and '\r' not in item
    if item_type is str:
        return False
    if item_type is int:
        return isinstance(item, int) and not isinstance(item, bool)
    return isinstance(item, (int, float)) and not isinstance(item, bool)


def _is_scalar_list(stored, item_type):
    if stored is _MISSING or stored is None:
        return True
    return isinstance(stored, list) and all(_is_scalar_item(item, item_type) for item in stored)


def _classify(annotation, stored, visiting):
    """Return ``(widget, optional, model_class)`` for one schema field."""
    inner, optional = _unwrap_optional(annotation)

    if inner is Any:
        if stored is _MISSING or stored is None or isinstance(stored, str):
            return 'text', optional, None
        return 'json', optional, None
    if inner is bool:
        return 'checkbox', optional, None
    if inner is int or inner is float:
        return 'number', optional, None
    if inner is datetime:
        return 'date', optional, None
    # Before the generic ``str`` check: a string enum is a ``str`` subclass.
    if _is_string_enum(inner):
        if not (stored is _MISSING or stored is None or isinstance(stored, str)):
            return 'readonly', optional, None
        return 'select', optional, inner
    if inner is EmailStr or (isinstance(inner, type) and issubclass(inner, str)):
        return 'text', optional, None
    if _is_model(inner):
        if inner in visiting or not (stored is _MISSING or stored is None or isinstance(stored, dict)):
            return 'readonly', optional, None
        return 'group', optional, inner
    if inner is dict or typing.get_origin(inner) is dict:
        return 'dict', optional, None
    if typing.get_origin(inner) is list:
        args = typing.get_args(inner)
        if len(args) == 1 and _is_model(args[0]):
            if args[0] in visiting or not (stored is _MISSING or stored is None or isinstance(stored, list)):
                return 'readonly', optional, None
            return 'rows', optional, args[0]
        if len(args) == 1 and args[0] in _LIST_ITEM_TYPES:
            if not _is_scalar_list(stored, args[0]):
                return 'readonly', optional, None
            return 'list', optional, None
    return 'readonly', optional, None


def _text_widget(name, widget):
    return 'textarea' if widget == 'text' and name == 'description' else widget


def _join(prefix, name):
    return f'{prefix}.{name}' if prefix else name


def date_text(stored):
    """The text a date input shows: midnight timestamps collapse to the bare date, anything else is shown in full."""
    match = _MIDNIGHT_DATE.match(stored)
    return match.group(1) if match else stored


_date_text = date_text


def _display(widget, stored):
    if stored is _MISSING or stored is None:
        return ''
    if widget == 'date':
        return date_text(stored) if isinstance(stored, str) else ''
    if widget in ('text', 'textarea', 'number'):
        return str(stored)
    if widget == 'select':
        return stored if isinstance(stored, str) else ''
    if widget == 'json':
        return json.dumps(stored, ensure_ascii=False)
    if widget == 'list':
        return '\n'.join(str(item) for item in stored) if isinstance(stored, list) else ''
    if widget == 'dict':
        # A raw string is what an earlier unparsable edit left behind: show it so it can be fixed.
        return stored if isinstance(stored, str) else json.dumps(stored, ensure_ascii=False)
    return ''


def _build_model_fields(stored_dict, schema_class, prefix, visiting):
    visiting = visiting | {schema_class}
    fields = []
    for name, info in schema_class.model_fields.items():
        stored = stored_dict.get(name, _MISSING)
        widget, optional, model = _classify(info.annotation, stored, visiting)
        widget = _text_widget(name, widget)
        post_name = _join(prefix, name)
        form_field = FormField(
            name=name,
            label=info.title or name,
            post_name=post_name,
            widget=widget,
            value=None if stored is _MISSING else stored,
            display=_display(widget, stored),
            required=info.is_required(),
            help=info.description or '',
            optional=optional,
        )
        if widget == 'select':
            form_field.choices = [member.value for member in model]
        elif widget == 'checkbox':
            form_field.value = bool(stored) if stored is not _MISSING else False
        elif widget == 'group':
            sub = stored if isinstance(stored, dict) else {}
            form_field.value = sub
            form_field.children = _build_model_fields(sub, model, post_name, visiting)
        elif widget == 'rows':
            stored_rows = stored if isinstance(stored, list) else []
            form_field.value = stored_rows
            form_field.children = _build_model_fields(
                {}, model, f'{post_name}.{ROW_INDEX_PLACEHOLDER}', visiting
            )
            for index, row in enumerate(stored_rows):
                row_dict = row if isinstance(row, dict) else {}
                form_field.rows.append(
                    _build_model_fields(row_dict, model, f'{post_name}.{index}', visiting)
                )
        fields.append(form_field)
    return fields


def _lock(form_field: FormField, note: str) -> FormField:
    """Turn ``form_field`` into a read-only display of its stored value."""
    stored = form_field.value
    form_field.widget = 'readonly'
    form_field.children = []
    form_field.rows = []
    form_field.choices = []
    form_field.required = False
    form_field.display = (
        '' if stored is None
        else stored if isinstance(stored, str)
        else json.dumps(stored, ensure_ascii=False)
    )
    form_field.locked_note = note
    return form_field


def build_entity_form_fields(meta: dict, schema_class, kind: str | None = None) -> list[FormField]:
    """Build the form descriptors for ``meta`` in the schema's field order.

    With ``kind``, the top-level fields in ``LOCKED_FORM_FIELDS[kind]`` are read-only.
    """
    fields = _build_model_fields(meta or {}, schema_class, '', frozenset())
    locked = LOCKED_FORM_FIELDS.get(kind, ())
    return [_lock(f, LOCKED_NOTES[kind]) if f.name in locked else f for f in fields]


def _is_blank(value):
    return value is None or str(value).strip() == ''


def _coerce_number(posted, annotation_inner):
    text = posted.strip()
    try:
        value = int(text) if annotation_inner is int else float(text)
    except ValueError:
        return posted
    # nan/inf are not valid JSON numbers; keep the raw text so validation reports it.
    if isinstance(value, float) and not math.isfinite(value):
        return posted
    return value


def _reject_constant(name):
    raise ValueError(f'non-finite JSON constant: {name}')


def _finite_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f'non-finite JSON number: {text}')
    return value


def _parse_json(text):
    """Parse ``text`` as JSON, or return ``_MISSING`` when it is not safe, finite JSON."""
    try:
        return json.loads(text, parse_constant=_reject_constant, parse_float=_finite_float)
    except (ValueError, RecursionError):
        return _MISSING


def _posted_row_has_content(post, row_prefix):
    marker = f'{row_prefix}.'
    return any(key.startswith(marker) and not _is_blank(post.get(key)) for key in post.keys())


def _row_indices(post, post_name):
    pattern = re.compile(rf'^{re.escape(post_name)}\.(\d{{1,6}})\.')
    indices = set()
    for key in post.keys():
        match = pattern.match(key)
        if match:
            indices.add(int(match.group(1)))
    return sorted(indices)


def _read_list(result, name, stored, posted, annotation):
    """Read a ``list`` widget (one item per line) into ``result[name]``."""
    text = posted.replace('\r\n', '\n')
    if text == _display('list', stored):
        return  # untouched: the stored list (or its absence) stays exactly as it was
    inner, _ = _unwrap_optional(annotation)
    item_type = typing.get_args(inner)[0]
    items = [line.strip() for line in text.split('\n')]
    items = [item for item in items if item]
    if item_type is not str:
        items = [_coerce_number(item, item_type) for item in items]
    if not items and (stored is _MISSING or stored is None):
        return
    result[name] = items


def _read_dict(result, name, stored, posted):
    """Read a ``dict`` widget (JSON in a textarea) into ``result[name]``."""
    if posted.strip() == _display('dict', stored) and stored is not _MISSING and stored is not None:
        return  # untouched
    if _is_blank(posted):
        if stored is _MISSING or stored is None:
            return
        result[name] = {}
        return
    parsed = _parse_json(posted)
    result[name] = parsed if isinstance(parsed, dict) else posted


def _read_model(stored_dict, schema_class, post, prefix, visiting, only=None):
    visiting = visiting | {schema_class}
    result = dict(stored_dict)
    for name, info in (schema_class.model_fields if only is None else only).items():
        stored = stored_dict.get(name, _MISSING)
        widget, optional, model = _classify(info.annotation, stored, visiting)
        widget = _text_widget(name, widget)
        if widget == 'readonly':
            continue
        post_name = _join(prefix, name)

        if widget == 'group':
            sub_stored = stored if isinstance(stored, dict) else {}
            sub = _read_model(sub_stored, model, post, post_name, visiting)
            if stored is _MISSING and not sub:
                continue
            if stored is None and not sub:
                continue
            result[name] = sub
        elif widget == 'rows':
            stored_rows = stored if isinstance(stored, list) else []
            rows = []
            for index in _row_indices(post, post_name):
                row_prefix = f'{post_name}.{index}'
                if not _posted_row_has_content(post, row_prefix):
                    continue
                row_stored = stored_rows[index] if index < len(stored_rows) else {}
                if not isinstance(row_stored, dict):
                    row_stored = {}
                rows.append(_read_model(row_stored, model, post, row_prefix, visiting))
            if not rows and (stored is _MISSING or stored is None):
                continue
            result[name] = rows
        elif widget in ('list', 'dict'):
            posted = post.get(post_name)
            posted = '' if posted is None else str(posted)
            if widget == 'list':
                _read_list(result, name, stored, posted, info.annotation)
            else:
                _read_dict(result, name, stored, posted)
        elif widget == 'checkbox':
            checked = post.get(post_name) is not None
            if stored is _MISSING and not checked:
                continue
            if stored is None and not checked:
                continue
            result[name] = checked
        else:
            posted = post.get(post_name)
            posted = '' if posted is None else str(posted)
            if _is_blank(posted):
                if stored is _MISSING or stored is None:
                    continue
                if widget == 'select' and stored == '':
                    continue  # an empty stored value shows as the empty option: untouched
                result[name] = None if optional and widget not in ('text', 'json') else ''
                continue
            if widget == 'number':
                inner, _ = _unwrap_optional(info.annotation)
                result[name] = _coerce_number(posted, inner)
            elif widget == 'date':
                shown = date_text(stored) if isinstance(stored, str) else None
                posted = posted.strip()
                result[name] = stored if posted == shown else posted
            elif widget == 'json':
                if posted.strip() == _display('json', stored):
                    result[name] = stored
                else:
                    parsed = _parse_json(posted)
                    result[name] = posted if parsed is _MISSING else parsed
            else:
                text = posted.replace('\r\n', '\n')
                result[name] = text
                inner, _ = _unwrap_optional(info.annotation)
                # An ``Any`` field takes a typed list or object; a string left as it was stays a string.
                if inner is Any and text.strip()[:1] in ('[', '{') and text != stored:
                    parsed = _parse_json(text)
                    if isinstance(parsed, (list, dict)):
                        result[name] = parsed
    return result


def read_entity_form_submission(meta: dict, schema_class, post, kind: str | None = None) -> dict:
    """Read a POST mapping back into a metadata dict, starting from ``meta``.

    With ``kind``, a locked field (see ``build_entity_form_fields``) keeps its stored value unless the
    POST carries a value for it; the form never does, so only a hand-made request can, and the update
    rules then refuse the change.
    """
    # A locked field without a posted value is left out of the read, so it keeps its stored value.
    skipped = {name for name in LOCKED_FORM_FIELDS.get(kind, ()) if name not in post}
    fields = {
        name: info for name, info in schema_class.model_fields.items() if name not in skipped
    }
    return _read_model(meta or {}, schema_class, post, '', frozenset(), only=fields)
