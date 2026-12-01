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
from typing import Any

from pydantic import BaseModel, EmailStr

ROW_INDEX_PLACEHOLDER = '__INDEX__'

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
    # text | textarea | number | checkbox | date | json | group | rows | readonly
    # ``json`` is an ``Any`` field whose stored value is a list, dict, number or bool.
    widget: str
    value: Any = None
    display: str = ''
    required: bool = False
    help: str = ''
    # Sub-fields of a ``group``, or the blank template row of a ``rows`` field.
    children: list['FormField'] = field(default_factory=list)
    # Existing rows of a ``rows`` field; each row is a list of FormField.
    rows: list[list['FormField']] = field(default_factory=list)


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


def _is_model(annotation):
    return isinstance(annotation, type) and issubclass(annotation, BaseModel)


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
    if inner is EmailStr or (isinstance(inner, type) and issubclass(inner, str)):
        return 'text', optional, None
    if _is_model(inner):
        if inner in visiting or not (stored is _MISSING or stored is None or isinstance(stored, dict)):
            return 'readonly', optional, None
        return 'group', optional, inner
    if typing.get_origin(inner) is list:
        args = typing.get_args(inner)
        if len(args) == 1 and _is_model(args[0]):
            if args[0] in visiting or not (stored is _MISSING or stored is None or isinstance(stored, list)):
                return 'readonly', optional, None
            return 'rows', optional, args[0]
    return 'readonly', optional, None


def _text_widget(name, widget):
    return 'textarea' if widget == 'text' and name == 'description' else widget


def _join(prefix, name):
    return f'{prefix}.{name}' if prefix else name


def _date_text(stored):
    """The text a date input shows: midnight timestamps collapse to the bare date, anything else is shown in full."""
    match = _MIDNIGHT_DATE.match(stored)
    return match.group(1) if match else stored


def _display(widget, stored):
    if stored is _MISSING or stored is None:
        return ''
    if widget == 'date':
        return _date_text(stored) if isinstance(stored, str) else ''
    if widget in ('text', 'textarea', 'number'):
        return str(stored)
    if widget == 'json':
        return json.dumps(stored, ensure_ascii=False)
    return ''


def _build_model_fields(stored_dict, schema_class, prefix, visiting):
    visiting = visiting | {schema_class}
    fields = []
    for name, info in schema_class.model_fields.items():
        stored = stored_dict.get(name, _MISSING)
        widget, _optional, model = _classify(info.annotation, stored, visiting)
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
        )
        if widget == 'checkbox':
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


def build_entity_form_fields(meta: dict, schema_class) -> list[FormField]:
    """Build the form descriptors for ``meta`` in the schema's field order."""
    return _build_model_fields(meta or {}, schema_class, '', frozenset())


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


def _read_model(stored_dict, schema_class, post, prefix, visiting):
    visiting = visiting | {schema_class}
    result = dict(stored_dict)
    for name, info in schema_class.model_fields.items():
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
                result[name] = None if optional and widget not in ('text', 'json') else ''
                continue
            if widget == 'number':
                inner, _ = _unwrap_optional(info.annotation)
                result[name] = _coerce_number(posted, inner)
            elif widget == 'date':
                shown = _date_text(stored) if isinstance(stored, str) else None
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


def read_entity_form_submission(meta: dict, schema_class, post) -> dict:
    """Read a POST mapping back into a metadata dict, starting from ``meta``."""
    return _read_model(meta or {}, schema_class, post, '', frozenset())
