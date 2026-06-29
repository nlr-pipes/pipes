import importlib
import inspect
from pathlib import Path

from pydantic import BaseModel

SCHEMA_REGISTRY: dict = {}


def build_schema_registry() -> dict:
    registry: dict = {}
    contrib_root = Path(__file__).parent.parent / 'family' / 'contrib'

    for schema_file in sorted(contrib_root.glob('*/schemas/*.py')):
        if schema_file.name == '__init__.py':
            continue

        family_name = schema_file.parent.parent.name
        file_stem = schema_file.stem

        # Build dotted module path: pipes.family.contrib.<family>.schemas.<stem>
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
                })

    return registry


def get_schema_class(family: str, class_name: str):
    for entry in SCHEMA_REGISTRY.get(family, []):
        if entry['name'] == class_name:
            return entry['model']
    return None
