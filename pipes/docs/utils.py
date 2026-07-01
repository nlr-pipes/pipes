import inspect
import types as _types
import typing
from typing import get_args, get_origin

from django.urls import reverse, NoReverseMatch
from pydantic import BaseModel
from pydantic_core import PydanticUndefined


def _extract_base_model_classes(annotation) -> set:
    """Recursively find all BaseModel subclasses in a type annotation (handles List, Optional, Union)."""
    result = set()
    origin = get_origin(annotation)
    if origin is not None:
        for arg in get_args(annotation):
            result.update(_extract_base_model_classes(arg))
    elif inspect.isclass(annotation) and issubclass(annotation, BaseModel) and annotation is not BaseModel:
        result.add(annotation)
    return result


def _format_type_annotation(annotation) -> str:
    """Return a short human-readable type label for a Python annotation."""
    if annotation is None:
        return '—'

    # PEP 604 union: X | Y (Python 3.10+)
    if hasattr(_types, 'UnionType') and isinstance(annotation, _types.UnionType):
        non_none = [a for a in get_args(annotation) if a is not type(None)]
        if len(non_none) == 1:
            return _format_type_annotation(non_none[0])
        return ' | '.join(_format_type_annotation(a) for a in non_none)

    origin = get_origin(annotation)

    # typing.Union / Optional
    if origin is typing.Union:
        non_none = [a for a in get_args(annotation) if a is not type(None)]
        if len(non_none) == 1:
            return _format_type_annotation(non_none[0])
        return ' | '.join(_format_type_annotation(a) for a in non_none)

    # List[X]
    if origin is list:
        args = get_args(annotation)
        if args:
            return f'List[{_format_type_annotation(args[0])}]'
        return 'List'

    # Dict[K, V]
    if origin is dict:
        args = get_args(annotation)
        if len(args) == 2:
            return f'Dict[{_format_type_annotation(args[0])}, {_format_type_annotation(args[1])}]'
        return 'Dict'

    # BaseModel subclass — just the class name (nested schema display handles the rest)
    if inspect.isclass(annotation) and issubclass(annotation, BaseModel) and annotation is not BaseModel:
        return annotation.__name__

    _simple = {str: 'str', int: 'int', float: 'float', bool: 'bool', bytes: 'bytes'}
    if annotation in _simple:
        return _simple[annotation]

    if inspect.isclass(annotation):
        return annotation.__name__

    return str(annotation)


def _format_default_value(value) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    elif value is None:
        return 'null'
    elif isinstance(value, list):
        if not value:
            return '[]'
        return f'[{", ".join(repr(v) for v in value)}]'
    elif isinstance(value, str):
        if value == '':
            return '""'
        return f'"{value}"'
    elif hasattr(value, '__name__'):
        return f'<{value.__name__}>'
    return str(value)


def _get_shallow_schema_fields(model_class) -> list:
    """Return [{field_name, description, required, field_type, default_value}] for a nested schema."""
    json_schema = model_class.model_json_schema()
    properties = json_schema.get('properties', {})
    required_fields = json_schema.get('required', [])

    field_defaults = {}
    for field_name, field_info in model_class.model_fields.items():
        if field_info.default is not PydanticUndefined:
            field_defaults[field_name] = field_info.default
        elif field_info.default_factory is not None:
            try:
                field_defaults[field_name] = field_info.default_factory()
            except Exception:
                field_defaults[field_name] = f"<{field_info.default_factory.__name__}>"

    rows = []
    for name, values in properties.items():
        field_type = None
        if name in model_class.model_fields:
            annotation = model_class.model_fields[name].annotation
            if not _extract_base_model_classes(annotation):
                field_type = _format_type_annotation(annotation)
            else:
                nested_cls = next(iter(_extract_base_model_classes(annotation)))
                field_type = nested_cls.__name__

        rows.append({
            'field_name': name,
            'description': values.get('description', '-'),
            'required': name in required_fields,
            'field_type': field_type,
            'default_value': _format_default_value(field_defaults[name]) if name in field_defaults else '—',
        })
    return rows


def get_pydantic_model_schema_data(pydantic_model):
    """Extract schema info in table-friendly format.

    Fields whose type is any BaseModel subclass get 'nested_schema_name' and
    'nested_schema_fields' set, regardless of which family the nested class comes from.
    """
    json_schema = pydantic_model.model_json_schema()
    properties = json_schema.get('properties', {})
    required_fields = json_schema.get('required', [])

    field_defaults = {}
    for field_name, field_info in pydantic_model.model_fields.items():
        if field_info.default is not PydanticUndefined:
            field_defaults[field_name] = field_info.default
        elif field_info.default_factory is not None:
            try:
                field_defaults[field_name] = field_info.default_factory()
            except Exception:
                field_defaults[field_name] = f"<{field_info.default_factory.__name__}>"

    schema_data = []
    for name, values in properties.items():
        nested_name = None
        nested_fields = None
        field_type = None

        if name in pydantic_model.model_fields:
            annotation = pydantic_model.model_fields[name].annotation
            nested_classes = _extract_base_model_classes(annotation)
            if nested_classes:
                cls = next(iter(nested_classes))
                nested_name = cls.__name__
                nested_fields = _get_shallow_schema_fields(cls)
            else:
                field_type = _format_type_annotation(annotation)

        is_required = name in required_fields
        row = {
            'field_name': name,
            'description': values.get('description', '-'),
            'required': is_required,
            'field_type': field_type,
            'default_value': _format_default_value(field_defaults[name]) if name in field_defaults else '—',
            'nested_schema_name': nested_name,
            'nested_schema_fields': nested_fields,
        }
        schema_data.append(row)

    return schema_data


def _is_orphaned(binding) -> bool:
    if binding is None:
        return False
    try:
        reverse(binding.view_name)
        return False
    except NoReverseMatch:
        return True
