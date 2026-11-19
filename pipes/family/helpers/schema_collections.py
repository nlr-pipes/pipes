"""Generic, schema-marker-driven collection walker.

Recurses through a raw metadata ``dict`` guided by a Pydantic schema class's
own field declarations, looking for any field whose `json_schema_extra`
carries a `pipes_collection_view` key matching a caller-given view name.

This module operates purely on the raw dict and the schema's `model_fields`
— it never calls `schema_class(**meta)` to re-validate the data, since
stored metadata may be slightly stale relative to the current schema and
this must never crash on read.

Nothing here is keyed on any specific family, kind, or field name; it is
driven entirely by the `pipes_collection_view` marker and the shape of each
field's type annotation.
"""
from typing import Callable

from pydantic import BaseModel

from pipes.family.helpers.schema_introspection import (
    extract_base_model_classes,
    is_list_annotation,
    list_item_annotation,
)


def walk_collection_view(
    schema_class: type[BaseModel],
    meta: dict,
    view_name: str,
    build_row: Callable[[dict, list], dict | None],
) -> list:
    """Walk `meta` following `schema_class`'s field declarations, collecting
    rows from every field marked `pipes_collection_view == view_name`.

    For each matching list field, `build_row(item, ancestors)` is called for
    every dict item in that list; non-`None` results are kept, in order.
    `ancestors` is the chain of frames `{'field_name', 'value', 'schema_class'}`
    describing each dict/class recursed INTO on the way down to (but not
    including) the matched field itself.
    """
    rows: list = []
    _walk(schema_class, meta, view_name, build_row, [], rows)
    return rows


def _walk(schema_class, value, view_name, build_row, ancestors, rows):
    if schema_class is None or not isinstance(value, dict):
        return

    for field_name, field_info in schema_class.model_fields.items():
        field_value = value.get(field_name)
        extra = field_info.json_schema_extra

        if (
            isinstance(extra, dict)
            and extra.get('pipes_collection_view') == view_name
            and isinstance(field_value, list)
        ):
            for item in field_value:
                if isinstance(item, dict):
                    row = build_row(item, ancestors)
                    if row is not None:
                        rows.append(row)

        nested_classes = extract_base_model_classes(field_info.annotation)
        if not nested_classes:
            continue
        nested_class = next(iter(nested_classes))

        if is_list_annotation(field_info.annotation) and list_item_annotation(field_info.annotation) is not None:
            if isinstance(field_value, list):
                for item in field_value:
                    if isinstance(item, dict):
                        frame = {'field_name': field_name, 'value': item, 'schema_class': nested_class}
                        _walk(nested_class, item, view_name, build_row, ancestors + [frame], rows)
        else:
            if isinstance(field_value, dict):
                frame = {'field_name': field_name, 'value': field_value, 'schema_class': nested_class}
                _walk(nested_class, field_value, view_name, build_row, ancestors + [frame], rows)
