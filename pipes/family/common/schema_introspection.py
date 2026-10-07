"""Generic Pydantic type-annotation introspection shared by the catalog detail
page (`metadata_display.py`) and the catalog edit form (`metadata_form.py`).

Nothing here is keyed on a field name or a family — it only inspects the
*shape* of a type annotation (nested model, list, dict, union, ...), so both
consumers automatically pick up any schema change on any family.
"""
import inspect
import types as _types
import typing
from typing import get_args, get_origin

from pydantic import BaseModel


def extract_base_model_classes(annotation) -> set:
    """Recursively find all BaseModel subclasses in a type annotation (handles
    List, Optional, Union, including a bare `Model | str` union)."""
    result = set()
    origin = get_origin(annotation)
    if origin is not None:
        for arg in get_args(annotation):
            result.update(extract_base_model_classes(arg))
    elif inspect.isclass(annotation) and issubclass(annotation, BaseModel) and annotation is not BaseModel:
        result.add(annotation)
    return result


def is_list_annotation(annotation) -> bool:
    """True if the annotation is a list, or a Union containing a list
    (e.g. `list[Team]`, `list[Team] | None`, `str | list[str] | None`)."""
    origin = get_origin(annotation)
    if origin is list:
        return True
    if hasattr(_types, 'UnionType') and isinstance(annotation, _types.UnionType):
        return any(is_list_annotation(a) for a in get_args(annotation))
    if origin is typing.Union:
        return any(is_list_annotation(a) for a in get_args(annotation))
    return False


def is_dict_annotation(annotation) -> bool:
    """True if the annotation is a plain dict, or a Union containing one
    (e.g. `dict | None`)."""
    if annotation is dict or get_origin(annotation) is dict:
        return True
    if hasattr(_types, 'UnionType') and isinstance(annotation, _types.UnionType):
        return any(is_dict_annotation(a) for a in get_args(annotation))
    if get_origin(annotation) is typing.Union:
        return any(is_dict_annotation(a) for a in get_args(annotation))
    return False


def non_none_union_args(annotation) -> tuple:
    """Return the non-`NoneType` members of a Union/`X | Y` annotation, or
    `(annotation,)` if it isn't a union at all."""
    origin = get_origin(annotation)
    is_union = origin is typing.Union or (hasattr(_types, 'UnionType') and isinstance(annotation, _types.UnionType))
    if not is_union:
        return (annotation,)
    return tuple(a for a in get_args(annotation) if a is not type(None))


def list_item_annotation(annotation):
    """Return the element annotation of a `list[X]` (or the list member of a
    union containing one), or `None` if there isn't one."""
    for arg in non_none_union_args(annotation):
        if get_origin(arg) is list:
            inner = get_args(arg)
            return inner[0] if inner else None
    return None
