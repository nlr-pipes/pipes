import inspect
from typing import get_args, get_origin

from django.urls import reverse, NoReverseMatch
from pydantic import BaseModel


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


def _format_default_value(value):
    if value is None:
        return 'null'
    elif isinstance(value, list):
        if not value:
            return '[]'
        return f'[{", ".join(repr(v) for v in value)}]'
    elif isinstance(value, str):
        return f'"{value}"'
    elif isinstance(value, bool):
        return str(value).lower()
    elif hasattr(value, '__name__'):
        return f'<{value.__name__}>'
    return str(value)


def _get_shallow_schema_fields(model_class) -> list:
    """Return [{field_name, description, required}] for a schema without recursing into nested types."""
    json_schema = model_class.model_json_schema()
    properties = json_schema.get('properties', {})
    required_fields = json_schema.get('required', [])
    return [
        {
            'field_name': name,
            'description': values.get('description', '-'),
            'required': name in required_fields,
        }
        for name, values in properties.items()
    ]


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
        if field_info.default is not None and field_info.default != ...:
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
        if name in pydantic_model.model_fields:
            annotation = pydantic_model.model_fields[name].annotation
            nested_classes = _extract_base_model_classes(annotation)
            if nested_classes:
                cls = next(iter(nested_classes))
                nested_name = cls.__name__
                nested_fields = _get_shallow_schema_fields(cls)

        row = {
            'field_name': name,
            'description': values.get('description', '-'),
            'required': name in required_fields,
            'default_value': _format_default_value(field_defaults.get(name)),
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
