"""Schema-driven editing for the catalog "Edit & Curate" form.

Mirrors `metadata_display.py`'s approach: given the Pydantic schema class that
validates a catalog item's metadata, derive the editable field list — names,
widgets, and one level of nested-object grouping — from the schema's own field
declarations, not from a hand-typed list per kind. A field added to any
family's catalog schema becomes editable automatically, with no view or
template change.

Scope (matches the catalog curation form's own stated boundary — ADR 0016 —
of editing "primary descriptive fields" rather than full structured content):
  - Every scalar field (str, int, float, bool), and every list of scalars,
    is editable.
  - A field whose type is a single nested Pydantic model is editable one
    level deep: each of *that* model's own scalar/list-of-scalar fields
    becomes an editable sub-field; anything deeper (a nested model, or a
    list of nested models) inside it is shown read-only.
  - A field whose type is a plain `dict` (no fixed sub-schema — e.g.
    `other`, or `requirements` under the default family) is editable one
    level deep for whichever keys the metadata already has, classified by
    their own runtime value shape.
  - A field whose type is `Model | str` (e.g. IFAC's dataset `location`) is
    edited as the structured group when the stored value is a dict, or as
    plain text when it validated as the string branch.
  - A field whose type is a list of nested models (e.g. `teams`,
    `expected_scenarios`) is read-only here — editing it means submitting a
    new config, same boundary the curation form already drew.
"""
from pipes.family.common.schema_introspection import (
    extract_base_model_classes, is_dict_annotation, is_list_annotation, list_item_annotation,
)

# Same structural exclusion as metadata_display.py's _HEADER_FIELDS, but for
# the edit form these two are rendered specially (prominent, pulled to the
# top) rather than hidden — the view does that pull, this module still
# describes them like any other field so the view has one single source of
# field descriptors to pull from.
_IDENTITY_FIELDS = ('name', 'display_name')


def _scalar_widget(annotation, value):
    """Classify a plain (non-list, non-nested, non-dict) annotation."""
    if annotation is bool:
        return 'checkbox'
    if annotation in (int, float):
        return 'number'
    text = '' if value is None else str(value)
    return 'textarea' if len(text) > 80 else 'text'


def _list_item_type(annotation):
    item = list_item_annotation(annotation)
    if item in (int, float):
        return item
    return str


def _describe_scalar_or_list(annotation, value):
    """A field that's either a list-of-scalars, or a Union that includes one
    (e.g. `list[str]`, `str | list[str] | None`). Widget follows the stored
    value's own shape when the schema allows more than one; falls back to
    the list widget when the schema requires one and there's no value yet."""
    if is_list_annotation(annotation) and not extract_base_model_classes(annotation):
        if isinstance(value, list) or not isinstance(value, str):
            return {'widget': 'list', 'value': value if isinstance(value, list) else [],
                    'item_type': _list_item_type(annotation)}
        return {'widget': 'text', 'value': value}
    return None


def _describe_nested_group(nested_class, value):
    """One level of a single nested Pydantic model: each of its own fields
    becomes a child descriptor, classified the same way a top-level field
    would be, except a nested/list-of-nested child is read-only (depth cap)."""
    value = value if isinstance(value, dict) else {}
    children = []
    for child_name, child_info in nested_class.model_fields.items():
        child_value = value.get(child_name)
        children.append(_describe_field(child_name, child_info.annotation, child_value, allow_group=False))
    return children


def _describe_open_dict_child(name, value):
    """Classify one key of a schema-less `dict` field (e.g. `other`,
    `requirements` under the default family) purely from its runtime value's
    shape — there's no fixed sub-schema to read a type annotation from."""
    if isinstance(value, dict):
        return {'name': name, 'widget': 'readonly', 'summary': 'edit via a new config submission'}
    if isinstance(value, list):
        if value and all(isinstance(v, dict) for v in value):
            return {'name': name, 'widget': 'readonly', 'summary': 'edit via a new config submission'}
        item_type = type(value[0]) if value and isinstance(value[0], (int, float)) else str
        return {'name': name, 'widget': 'list', 'value': value, 'item_type': item_type}
    if isinstance(value, bool):
        return {'name': name, 'widget': 'checkbox', 'value': value}
    if isinstance(value, (int, float)):
        return {'name': name, 'widget': 'number', 'value': value}
    return {'name': name, 'widget': _scalar_widget(str, value), 'value': value}


def _describe_field(name, annotation, value, allow_group=True):
    nested_classes = extract_base_model_classes(annotation)

    if nested_classes and is_list_annotation(annotation):
        count = len(value) if isinstance(value, list) else 0
        return {'name': name, 'widget': 'readonly',
                'summary': f'{count} item{"s" if count != 1 else ""} — edit via a new config submission'}

    if nested_classes:
        if isinstance(value, dict) or value in (None, ''):
            if not allow_group:
                # A nested model found while already one level deep (inside
                # another group) — stop recursing, same as a list-of-models.
                return {'name': name, 'widget': 'readonly',
                        'summary': 'edit via a new config submission'}
            nested_class = next(iter(nested_classes))
            return {'name': name, 'widget': 'group',
                     'children': _describe_nested_group(nested_class, value)}
        # Validated as the non-model branch of a `Model | str` union.
        return {'name': name, 'widget': 'text', 'value': value}

    if is_dict_annotation(annotation):
        if not allow_group:
            return {'name': name, 'widget': 'readonly', 'summary': 'edit via a new config submission'}
        value = value if isinstance(value, dict) else {}
        children = [_describe_open_dict_child(child_name, child_value) for child_name, child_value in value.items()]
        return {'name': name, 'widget': 'group', 'children': children, 'is_open_dict': True}

    scalar_or_list = _describe_scalar_or_list(annotation, value)
    if scalar_or_list is not None:
        return {'name': name, **scalar_or_list}

    return {'name': name, 'widget': _scalar_widget(annotation, value), 'value': value}


def build_metadata_form_fields(meta: dict, schema_class) -> dict:
    """Return `{'identity': [...], 'fields': [...]}` field descriptors for the
    edit form, derived from `schema_class.model_fields` in declared order.

    `identity` holds the `name`/`display_name` descriptors (shown prominently
    at the top of the form by the template); `fields` holds every other field
    the schema declares, in schema order — this is the part that's genuinely
    schema-driven: it is not a hand-typed list per kind, so a field added to
    any family's catalog schema appears here automatically.
    """
    identity = []
    fields = []
    for field_name, field_info in schema_class.model_fields.items():
        value = meta.get(field_name)
        descriptor = _describe_field(field_name, field_info.annotation, value)
        descriptor['required'] = field_info.is_required()
        if field_name in _IDENTITY_FIELDS:
            identity.append(descriptor)
        else:
            fields.append(descriptor)
    return {'identity': identity, 'fields': fields}


def _coerce_list(raw_text, item_type):
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    if item_type is str:
        return lines
    coerced = []
    for line in lines:
        try:
            coerced.append(item_type(line))
        except (TypeError, ValueError):
            coerced.append(line)
    return coerced


def _read_field(descriptor, post_data, prefix, existing_value):
    """Read one field's new value from POST data per its widget, applying the
    same minimal-diff rule the original hand-written view used: don't create
    a brand-new metadata key for a field the admin left untouched and blank;
    do write it if it already has a key (including to clear it), or if the
    submitted value is non-empty.
    """
    widget = descriptor['widget']
    name = prefix + descriptor['name']
    had_key = existing_value is not None

    if widget == 'readonly':
        return existing_value, False  # never touched — same as a disabled input

    if widget == 'checkbox':
        checked = post_data.get(name) is not None
        if checked or had_key:
            return checked, True
        return existing_value, False

    if widget == 'list':
        raw = post_data.get(name, '')
        new_list = _coerce_list(raw, descriptor.get('item_type', str))
        if new_list or had_key:
            return new_list, True
        return existing_value, False

    if widget == 'number':
        raw = (post_data.get(name) or '').strip()
        if raw:
            try:
                return (float(raw) if '.' in raw else int(raw)), True
            except ValueError:
                return existing_value, False
        if had_key:
            return None, True
        return existing_value, False

    if widget == 'group':
        base = dict(existing_value) if isinstance(existing_value, dict) else {}
        changed = False
        for child in descriptor['children']:
            child_existing = base.get(child['name'])
            new_val, child_changed = _read_field(child, post_data, name + '.', child_existing)
            if child_changed:
                base[child['name']] = new_val
                changed = True
        if changed or had_key:
            return base, True
        return existing_value, False

    # text / textarea
    raw = post_data.get(name, '').strip()
    if raw or had_key:
        return raw, True
    return existing_value, False


def apply_metadata_form_submission(meta: dict, schema_class, post_data) -> dict:
    """Reconstruct the metadata dict from submitted form data, using the same
    field descriptors `build_metadata_form_fields` would show for `meta`.

    `post_data` only needs `.get(key, default='')`. Fields rendered read-only
    (lists of nested models, or anything found two levels deep) are left
    exactly as they already were, the same way a disabled HTML input is never
    submitted — there's no special-casing of specific field names here.
    """
    new_meta = dict(meta)
    descriptors = build_metadata_form_fields(meta, schema_class)
    for descriptor in descriptors['identity'] + descriptors['fields']:
        name = descriptor['name']
        existing = meta.get(name)
        new_val, changed = _read_field(descriptor, post_data, '', existing)
        if changed:
            new_meta[name] = new_val
    return new_meta
