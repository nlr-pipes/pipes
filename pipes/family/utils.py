import importlib

from pipes.family.models import Family, FamilyKind


def get_validator_class(family):
    entry = Family.objects.get(name=family)
    module_path, class_name = entry.validator.rsplit('.', 1)
    return getattr(importlib.import_module(module_path), class_name)


def get_update_policy_class(family):
    """Load the update policy orchestrator for a family.
    Derives path by replacing 'validators.<X>Validator' with 'policies.<X>UpdatePolicy'.
    Returns None if no validator is configured for the family.
    """
    entry = Family.objects.get(name=family)
    if not entry.validator:
        return None
    # e.g. 'pipes.family.contrib.default.validators.DefaultValidator'
    #   -> 'pipes.family.contrib.default.policies.DefaultUpdatePolicy'
    validator_path = entry.validator
    module_path, validator_class_name = validator_path.rsplit('.', 1)
    # e.g. 'DefaultValidator' -> 'DefaultUpdatePolicy'
    policy_class_name = validator_class_name.replace('Validator', 'UpdatePolicy')
    # e.g. '...validators' -> '...policies'
    policy_module_path = module_path.replace('.validators', '.policies')
    return getattr(importlib.import_module(policy_module_path), policy_class_name)


def get_kind_label(family, kind, plural=False):
    obj = FamilyKind.objects.filter(family=family, kind=kind).first()
    if not obj:
        return kind.replace('_', ' ').title()
    return obj.label_plural if plural and obj.label_plural else obj.label
