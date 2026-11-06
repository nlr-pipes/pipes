"""Schema-driven detail-page rendering for catalog metadata.

Given the Pydantic schema class that validated a piece of catalog metadata, and
the metadata dict itself, decide what to show and how to group it — purely from
the schema's own field declarations (order, annotation shape) and the metadata's
own runtime values. Nothing here is keyed on a specific field name or on which
family a schema belongs to, so a field added to any family's schema (or a new
family entirely) is picked up automatically with no template or view change.

Grouping rule: a field whose resolved type is a nested Pydantic model (directly,
in a list, or in a `Model | str`-style union), or a plain `dict`, gets its own
section. Everything else (scalars and lists of scalars) is collected into one
shared "Details" section, in schema declaration order.
"""
from pipes.family.helpers.schema_introspection import (
    extract_base_model_classes, is_dict_annotation, is_list_annotation,
)

# Fields whose role is already covered by a catalog detail page's own header
# (title, display name, lead description) across every current and foreseeable
# catalog schema. This is a structural exclusion to avoid showing the same
# value twice on the page, not a per-kind/per-family field allowlist — every
# other field, on any schema, is shown.
_HEADER_FIELDS = frozenset({'name', 'display_name', 'description'})

# Fields pulled out of the generic metadata table into the detail page's
# dedicated "Team & Contacts" section (build_team_contact_sections below) —
# excluded here so they don't also render inside the generic section.
_TEAM_CONTACT_FIELDS = frozenset({'authors', 'teams'})

# Fields that must always render a section, even when empty — the normal
# "skip empty values" rule (every other field on every schema) doesn't apply
# to these, so a viewer always sees the field rather than it silently
# disappearing because nobody filled it in yet.
_ALWAYS_SHOWN_FIELDS = frozenset({'authors'})


def _classify_by_annotation(annotation):
    """Return 'nested_list', 'nested', 'dict', or 'scalar' for a schema field's
    annotation, used when a schema class is available."""
    nested_classes = extract_base_model_classes(annotation)
    if nested_classes and is_list_annotation(annotation):
        return 'nested_list'
    if nested_classes:
        return 'nested'
    if is_dict_annotation(annotation):
        return 'dict'
    return 'scalar'


def _classify_by_value(value):
    """Fallback classification purely from a runtime value's shape, used when
    no schema class is available for a field."""
    if isinstance(value, dict):
        return 'dict'
    if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
        return 'nested_list'
    return 'scalar'


def build_metadata_sections(meta: dict, schema_class=None) -> list:
    """Build an ordered list of detail-page sections for a catalog metadata dict.

    Each section is one of:
      {'title': <raw field name>, 'kind': 'rows', 'rows': [(key, value), ...]}
      {'title': <raw field name>, 'kind': 'block', 'value': <value>}

    `title` and row keys are raw field/dict-key names (snake_case) — the
    template applies the existing `pretty_key` filter uniformly, so labelling
    stays in one place. Values are rendered with the existing `nested_value`
    filter, which already handles scalars, bools, URLs, and arbitrarily nested
    dicts/lists recursively.

    When `schema_class` is given, fields are walked in that schema's own
    declaration order (`model_fields`) — including fields the metadata dict
    doesn't happen to have — so the page layout always matches the schema file.
    Without a schema class (defensive fallback for a kind with no registered
    schema), fields are walked in the metadata dict's own order and classified
    from their runtime value shape instead of a type annotation.
    """
    details_rows = []
    structured_sections = []

    if schema_class is not None:
        field_names = list(schema_class.model_fields.keys())
    else:
        field_names = list(meta.keys())

    for field_name in field_names:
        if field_name in _HEADER_FIELDS or field_name in _TEAM_CONTACT_FIELDS:
            continue
        value = meta.get(field_name)
        if value in (None, '', [], {}):
            if field_name in _ALWAYS_SHOWN_FIELDS:
                structured_sections.append({'title': field_name, 'kind': 'block', 'value': 'Unknown'})
            continue

        if schema_class is not None:
            field_info = schema_class.model_fields[field_name]
            shape = _classify_by_annotation(field_info.annotation)
        else:
            shape = _classify_by_value(value)

        if shape == 'nested_list':
            structured_sections.append({'title': field_name, 'kind': 'block', 'value': value})
        elif shape in ('nested', 'dict'):
            if isinstance(value, dict):
                structured_sections.append({'title': field_name, 'kind': 'rows', 'rows': list(value.items())})
            else:
                # A `Model | str`-style union field (e.g. a dataset's `location`)
                # that happened to validate as the plain-string branch.
                structured_sections.append({'title': field_name, 'kind': 'block', 'value': value})
        else:
            details_rows.append((field_name, value))

    sections = []
    if details_rows:
        sections.append({'title': 'details', 'kind': 'rows', 'rows': details_rows})
    sections.extend(structured_sections)
    return sections


def build_team_contact_sections(meta: dict, schema_class=None) -> list:
    """Build the detail page's "Team & Contacts" section — the subset of
    `_TEAM_CONTACT_FIELDS` (`authors`, `teams`) a schema declares, in the
    same schema-driven shape `build_metadata_sections` returns for every
    other field. A schema with neither field (e.g. `CatalogDatasetSchema`
    today has only `authors`) simply contributes less, no template change
    needed; a schema with neither contributes nothing and the caller should
    skip rendering the section entirely.

    `authors` is always included, even empty, to match
    `build_metadata_sections`'s pre-existing `_ALWAYS_SHOWN_FIELDS` behavior
    for that field (a viewer always sees whether an item has declared
    authors, not just when it does).
    """
    if schema_class is not None:
        field_names = [f for f in schema_class.model_fields if f in _TEAM_CONTACT_FIELDS]
    else:
        field_names = [f for f in meta.keys() if f in _TEAM_CONTACT_FIELDS]

    sections = []
    for field_name in field_names:
        value = meta.get(field_name)
        if value in (None, '', [], {}):
            if field_name == 'authors':
                sections.append({'title': field_name, 'kind': 'block', 'value': 'Unknown'})
            continue
        sections.append({'title': field_name, 'kind': 'block', 'value': value})
    return sections
