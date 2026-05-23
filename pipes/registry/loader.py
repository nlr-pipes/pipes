import importlib

from pipes.registry.models import ValidatorEntry


def get_validator_class(family):
    """Load and return the validator class for a family via ValidatorEntry.python_path."""
    entry = ValidatorEntry.objects.get(family=family)
    module_path, class_name = entry.python_path.rsplit('.', 1)
    module = importlib.import_module(module_path)
    return getattr(module, class_name)
