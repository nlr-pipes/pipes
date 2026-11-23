"""Apply and validate a schema-driven metadata form POST (shared by the
curation action view and the master edit view)."""
from pipes.family.common.validators import BaseValidator
from pipes.family.helpers.metadata_form import (
    apply_metadata_form_submission, validate_required_non_empty_fields,
)
from pipes.family.utils import get_catalog_schema_class


class MetadataFormError(Exception):
    """A rejected submission; carries the attempted metadata for re-rendering."""

    def __init__(self, message, attempted=None):
        super().__init__(message)
        self.message = message
        self.attempted = attempted


def no_schema_message(family):
    """Shown, and raised, wherever a family has no registered catalog schema."""
    return (f"No schema is registered for family '{family}'. "
            'Metadata cannot be edited until the family is synced '
            '(run the sync_families management command).')


def apply_and_validate_metadata(current_metadata, family, kind, post):
    schema_class = get_catalog_schema_class(family, kind)
    if schema_class is None:
        raise MetadataFormError(no_schema_message(family))
    new_metadata = apply_metadata_form_submission(current_metadata, schema_class, post)
    validator_class = type(
        '_CatalogMetadataValidator', (BaseValidator,), {'SCHEMA_CLASS': schema_class})
    validator = validator_class(new_metadata)
    non_empty_errors = validate_required_non_empty_fields(new_metadata, schema_class)
    if not validator.validate() or non_empty_errors:
        raise MetadataFormError('; '.join(validator.errors + non_empty_errors), new_metadata)
    return new_metadata
