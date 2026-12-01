import importlib

from pipes.family.models import Family, FamilyKind


def get_validator_class(family):
    entry = Family.objects.get(name=family)
    module_path, class_name = entry.validator.rsplit('.', 1)
    return getattr(importlib.import_module(module_path), class_name)


def get_update_policy_class(family):
    """Load the update policy orchestrator for a family.
    Derives path by replacing 'validators.<X>Validator' with 'policies.<X>UpdatePolicy'.
    Returns None if no validator is configured for the family. A family without
    its own policies module falls back to the Default family's orchestrator,
    since families share the Default kinds and date fields.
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
    try:
        policy_module = importlib.import_module(policy_module_path)
    except ModuleNotFoundError as exc:
        if exc.name != policy_module_path:
            raise
        from pipes.family.contrib.default.policies import DefaultUpdatePolicy
        return DefaultUpdatePolicy
    return getattr(policy_module, policy_class_name)


def get_kind_label(family, kind, plural=False):
    obj = FamilyKind.objects.filter(family=family, kind=kind).first()
    if not obj:
        label = kind.replace('_', ' ').title()
        if plural and not label.endswith('s'):
            label += 's'
        return label
    return obj.label_plural if plural and obj.label_plural else obj.label


def get_catalog_schema_class(family, kind):
    """Return the Pydantic schema class that validates a standalone catalog
    kind ('catalog_model' or 'catalog_dataset') for a family, or None if the
    family's validator doesn't register one for that kind.

    This is the single source of truth catalog detail pages introspect to
    render metadata schema-driven (field list, order, and nesting shape) —
    a schema change in any family's validators/schemas picks up automatically,
    with no detail-page template change required. Resolution walks the same
    validator class each kind's own validate() dispatches to
    (CATALOG_KIND_VALIDATORS on DefaultValidator/IfacValidator), not a
    separate lookup table, so it can never drift from what actually validated
    the metadata.
    """
    try:
        validator_class = get_validator_class(family)
    except Family.DoesNotExist:
        # A stale entity can reference a family no longer in the registry — the
        # detail page falls back to classifying fields by their runtime value
        # shape (see build_metadata_sections) rather than failing to render.
        return None
    kind_validators = getattr(validator_class, 'CATALOG_KIND_VALIDATORS', None)
    if not kind_validators or kind not in kind_validators:
        return None
    return kind_validators[kind].SCHEMA_CLASS


def get_collection_view_extractor(family, view_name):
    """Return the `build_row` callback a family's validator registers for a
    given `pipes_collection_view` marker name, or None if the family's
    validator doesn't register one for that view.

    Resolution walks the same validator class `get_validator_class` loads for
    the family (`COLLECTION_VIEW_EXTRACTORS`), so callers (e.g. catalog detail
    views) never hardcode a family name to find the right extractor.
    """
    try:
        validator_class = get_validator_class(family)
    except Family.DoesNotExist:
        return None
    extractors = getattr(validator_class, 'COLLECTION_VIEW_EXTRACTORS', {})
    return extractors.get(view_name)
