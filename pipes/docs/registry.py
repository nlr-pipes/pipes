import importlib
import inspect
from pathlib import Path
from typing import get_args, get_origin

from pydantic import BaseModel

SCHEMA_REGISTRY: dict = {}


def _extract_model_classes(annotation) -> set:
    """Recursively find all BaseModel subclasses in a type annotation."""
    result = set()
    origin = get_origin(annotation)
    if origin is not None:
        for arg in get_args(annotation):
            result.update(_extract_model_classes(arg))
    elif inspect.isclass(annotation) and issubclass(annotation, BaseModel) and annotation is not BaseModel:
        result.add(annotation)
    return result


def build_schema_registry() -> dict:
    registry: dict = {}
    contrib_root = Path(__file__).parent.parent / 'family' / 'contrib'

    for schema_file in sorted(contrib_root.glob('*/schemas/*.py')):
        if schema_file.name == '__init__.py':
            continue

        family_name = schema_file.parent.parent.name
        file_stem = schema_file.stem

        module_path = f'pipes.family.contrib.{family_name}.schemas.{file_stem}'
        try:
            module = importlib.import_module(module_path)
        except Exception:
            continue

        for attr_name in dir(module):
            obj = getattr(module, attr_name)
            if (
                inspect.isclass(obj)
                and issubclass(obj, BaseModel)
                and obj is not BaseModel
                and obj.__module__ == module_path
            ):
                registry.setdefault(family_name, []).append({
                    'name': attr_name,
                    'model': obj,
                    'file': file_stem,
                    'is_top_level': False,
                })

    # A schema is top-level if no other schema in the same family references it
    # as a field type (directly or via List/Optional/Union/etc.).
    for family_name, entries in registry.items():
        all_models = {e['model'] for e in entries}
        referenced: set = set()
        for entry in entries:
            for field_info in entry['model'].model_fields.values():
                for cls in _extract_model_classes(field_info.annotation):
                    if cls in all_models:
                        referenced.add(cls)
        for entry in entries:
            entry['is_top_level'] = entry['model'] not in referenced

    return registry


def get_schema_class(family: str, class_name: str):
    for entry in SCHEMA_REGISTRY.get(family, []):
        if entry['name'] == class_name:
            return entry['model']
    return None


def get_family_class_map(family: str) -> dict:
    """Return {model_class: name} for all schemas in a family (used for nested-schema linking)."""
    return {e['model']: e['name'] for e in SCHEMA_REGISTRY.get(family, [])}
