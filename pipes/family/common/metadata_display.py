"""Schema-driven detail-page rendering for catalog metadata.

Given the Pydantic schema class that validated a piece of catalog metadata, and
the metadata dict itself, decide what to show and how to group it — purely from
the schema's own field declarations (order, annotation shape) and the metadata's
own runtime values. Nothing here is keyed on a specific field name or on which
family a schema belongs to, so a field added to any family's schema (or a new
family entirely) is picked up automatically with no template or view change.

Grouping rule: a field whose resolved type is a nested Pydantic model (directly,
in a list, or in a `Model | str`-style union), or a plain `dict`, gets its own
section. Everything else (scalars and lists of scalars) is collected into one
shared "Details" section, in schema declaration order.
"""
import inspect
import types as _types
import typing
from typing import get_args, get_origin

from pydantic import BaseModel

# Fields whose role is already covered by a catalog detail page's own header
# (title, display name, lead description) across every current and foreseeable
# catalog schema. This is a structural exclusion to avoid showing the same
# value twice on the page, not a per-kind/per-family field allowlist — every
# other field, on any schema, is shown.
_HEADER_FIELDS = frozenset({'name', 'display_name', 'description'})


def _extract_base_model_classes(annotation) -> set:
    """Recursively find all BaseModel subclasses in a type annotation (handles
    List, Optional, Union, including a bare `Model | str` union)."""
    result = set()
    origin = get_origin(annotation)
    if origin is not None:
        for arg in get_args(annotation):
            result.update(_extract_base_model_classes(arg))
    elif inspect.isclass(annotation) and issubclass(annotation, BaseModel) and annotation is not BaseModel:
        result.add(annotation)
    return result


def _is_list_annotation(annotation) -> bool:
    """True if the annotation is a list, or a Union containing a list
    (e.g. `list[Team]`, `list[Team] | None`)."""
    origin = get_origin(annotation)
    if origin is list:
        return True
    if hasattr(_types, 'UnionType') and isinstance(annotation, _types.UnionType):
        return any(_is_list_annotation(a) for a in get_args(annotation))
    if origin is typing.Union:
        return any(_is_list_annotation(a) for a in get_args(annotation))
    return False


def _is_dict_annotation(annotation) -> bool:
    return annotation is dict or get_origin(annotation) is dict


def _classify_by_annotation(annotation):
    """Return 'nested_list', 'nested', 'dict', or 'scalar' for a schema field's
    annotation, used when a schema class is available."""
    nested_classes = _extract_base_model_classes(annotation)
    if nested_classes and _is_list_annotation(annotation):
        return 'nested_list'
    if nested_classes:
        return 'nested'
    if _is_dict_annotation(annotation):
        return 'dict'
    return 'scalar'


def _classify_by_value(value):
    """Fallback classification purely from a runtime value's shape, used when
    no schema class is available for a field."""
    if isinstance(value, dict):
        return 'dict'
    if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
        return 'nested_list'
    return 'scalar'


def build_metadata_sections(meta: dict, schema_class=None) -> list:
    """Build an ordered list of detail-page sections for a catalog metadata dict.

    Each section is one of:
      {'title': <raw field name>, 'kind': 'rows', 'rows': [(key, value), ...]}
      {'title': <raw field name>, 'kind': 'block', 'value': <value>}

    `title` and row keys are raw field/dict-key names (snake_case) — the
    template applies the existing `pretty_key` filter uniformly, so labelling
    stays in one place. Values are rendered with the existing `nested_value`
    filter, which already handles scalars, bools, URLs, and arbitrarily nested
    dicts/lists recursively.

    When `schema_class` is given, fields are walked in that schema's own
    declaration order (`model_fields`) — including fields the metadata dict
    doesn't happen to have — so the page layout always matches the schema file.
    Without a schema class (defensive fallback for a kind with no registered
    schema), fields are walked in the metadata dict's own order and classified
    from their runtime value shape instead of a type annotation.
    """
    details_rows = []
    structured_sections = []

    if schema_class is not None:
        field_names = list(schema_class.model_fields.keys())
    else:
        field_names = list(meta.keys())

    for field_name in field_names:
        if field_name in _HEADER_FIELDS:
            continue
        if field_name not in meta:
            continue
        value = meta[field_name]
        if value in (None, '', [], {}):
            continue

        if schema_class is not None:
            field_info = schema_class.model_fields[field_name]
            shape = _classify_by_annotation(field_info.annotation)
        else:
            shape = _classify_by_value(value)

        if shape == 'nested_list':
            structured_sections.append({'title': field_name, 'kind': 'block', 'value': value})
        elif shape in ('nested', 'dict'):
            if isinstance(value, dict):
                structured_sections.append({'title': field_name, 'kind': 'rows', 'rows': list(value.items())})
            else:
                # A `Model | str`-style union field (e.g. a dataset's `location`)
                # that happened to validate as the plain-string branch.
                structured_sections.append({'title': field_name, 'kind': 'block', 'value': value})
        else:
            details_rows.append((field_name, value))

    sections = []
    if details_rows:
        sections.append({'title': 'details', 'kind': 'rows', 'rows': details_rows})
    sections.extend(structured_sections)
    return sections
