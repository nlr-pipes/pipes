"""Schema-driven editing for the catalog "Edit & Curate" form.

Mirrors `metadata_display.py`'s approach: given the Pydantic schema class that
validates a catalog item's metadata, derive the editable field list — names,
widgets, nested grouping, and repeatable rows — from the schema's own field
declarations, not from a hand-typed list per kind. A field added to any
family's catalog schema becomes editable automatically, with no view or
template change.

Scope (matches the catalog curation form's own stated boundary — ADR 0016 —
of editing "primary descriptive fields" rather than full structured content):
  - Every scalar field (str, int, float, bool), and every list of scalars,
    is editable.
  - A field whose type is a single nested Pydantic model is editable,
    recursively, to whatever depth the schema actually has — the same
    unbounded recursion the detail page's `metadata_display.py` already
    uses, not an arbitrary cap. The only thing that stops recursion is an
    actually self-referential schema (a model that nests itself, directly
    or through another model) — `_describe_field` tracks which model
    classes are already open on the current path and falls back to
    read-only the moment one would repeat, so a cyclic schema can't hang
    the form; no current family's schema is actually cyclic, so in
    practice every nested field, at every depth, is editable.
  - A field whose type is a plain `dict` (no fixed sub-schema — e.g.
    `other`, a model's/dataset's `location`/`schema_info` under the default
    family, or a nested model's own `misc` field under IFAC) is editable as
    repeatable key/value rows (`dict_group` widget). Each existing key
    whose value is a string (or unset) is fully editable, key and value
    both, and a new key can always be added via Add Row — new values are
    always stored as plain strings, never type-guessed. A key whose
    existing value is something else (bool, number, list, nested dict) is
    shown read-only (its real value, JSON-encoded, round-trips through a
    hidden input) — not editable as text, but still removable like any row.
  - A field whose type is `Model | str` (e.g. IFAC's dataset `location`) is
    edited as the structured group when the stored value is a dict, or as
    plain text when it validated as the string branch.
  - A field whose type is a list of nested models (e.g. `teams`,
    `expected_scenarios`, `requirements.spatial` under IFAC's
    `Requirements`, or `general_data_description.examples` three levels
    into `inputs`) is editable as a repeatable set of rows — one mini-form
    per item, each row exposing that item model's own fields, recursively,
    same unbounded-but-cycle-safe rule as a single nested model — with Add
    Row / Remove Row.
  - `description` is `str` under the default family but `list[str]` under
    IFAC's `ToolSchema`; when it's list-shaped it's editable as a
    one-paragraph-per-line list field like any other list, not disabled.

Every field descriptor carries a `post_name` — its fully-qualified dotted
POST key, computed here rather than by template-side string concatenation
(e.g. `"maturity.software_license"`, `"teams.0.organization"`, or
`"teams.__INDEX__.organization"` for a blank row template a client clones).
`apply_metadata_form_submission` reads POST data keyed by that same
`post_name`, so the two can never drift apart.
"""
import json
import re

from pipes.family.helpers.schema_introspection import (
    extract_base_model_classes, is_dict_annotation, is_list_annotation, list_item_annotation,
    non_none_union_args,
)

# Same structural exclusion as metadata_display.py's _HEADER_FIELDS, but for
# the edit form these two are rendered specially (prominent, pulled to the
# top) rather than hidden — the view does that pull, this module still
# describes them like any other field so the view has one single source of
# field descriptors to pull from.
_IDENTITY_FIELDS = ('name', 'display_name')

# Placeholder a client-side "Add Row" button substitutes with the next row
# index before cloning a blank row's markup into the live form.
ROW_INDEX_PLACEHOLDER = '__INDEX__'


def _scalar_widget(annotation, value):
    """Classify a plain (non-list, non-nested, non-dict) annotation.

    `non_none_union_args` unwraps an `X | None` union to just `X` first —
    without it, `bool | None`/`int | None`/`float | None` (e.g.
    GeneralDataDescription.private/NDA) would never match the `is bool`/
    `in (int, float)` checks below (a Union object is never `is bool`),
    silently falling through to a plain text input for what should be a
    checkbox or number field.
    """
    unwrapped = non_none_union_args(annotation)
    scalar_annotation = unwrapped[0] if len(unwrapped) == 1 else annotation
    if scalar_annotation is bool:
        return 'checkbox'
    if scalar_annotation in (int, float):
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


def _describe_nested_group(nested_class, value, post_name, visited):
    """One level of a single nested Pydantic model: each of its own fields
    becomes a child descriptor, classified the same way a top-level field
    would be, recursing to whatever depth the schema has — `visited`
    (the set of model classes already open on this path) is how
    `_describe_field` detects and stops an actual cycle, not a fixed
    depth cap."""
    value = value if isinstance(value, dict) else {}
    children = []
    for child_name, child_info in nested_class.model_fields.items():
        child_value = value.get(child_name)
        children.append(_describe_field(
            child_name, child_info.annotation, child_value,
            post_name=f'{post_name}.{child_name}', visited=visited,
        ))
    return children


def _is_scalar(item):
    return item is None or isinstance(item, (str, int, float, bool))


def _describe_dict_group(name, value, post_name):
    """A field whose type is a plain `dict` with no fixed sub-schema (e.g.
    `other`, a nested model's own `misc`, or `requirements` under the
    default family) — editable as repeatable key/value rows, at any depth
    (there's nothing further to cap: a flat dict has no structure beyond
    its own keys). Each existing key becomes one row: a string value (or
    unset) is a plain editable text row; a list of scalars (e.g.
    `requirements.model_years: [2026, 2030, ...]`) is editable as a
    comma-separated text row (`is_list`), reparsed and per-item
    type-coerced (int, then float, else string) on save — this is the one
    exception to "new/edited dict values are always plain strings" (see
    module docstring), because an *existing* list value already carries a
    definite element shape to preserve, unlike a brand-new key typed from
    scratch. Any other value shape (nested dict/object, list of
    dicts/objects) is shown read-only but still removable, round-tripped
    verbatim via a hidden JSON-encoded input so a save that doesn't touch
    this field can't silently corrupt it."""
    value = value if isinstance(value, dict) else {}
    rows = []
    for key, val in value.items():
        if val is None or isinstance(val, str):
            rows.append({'key': key, 'editable': True, 'is_list': False, 'value': val or ''})
        elif isinstance(val, list) and all(_is_scalar(item) for item in val):
            rows.append({'key': key, 'editable': True, 'is_list': True,
                         'value': ', '.join('' if item is None else str(item) for item in val)})
        else:
            rows.append({'key': key, 'editable': False, 'is_list': False, 'json_value': json.dumps(val)})
    return {'name': name, 'post_name': post_name, 'widget': 'dict_group', 'rows': rows}


def _describe_list_group(name, nested_class, value, post_name, visited):
    """A field whose type is a list of nested Pydantic models (e.g.
    `teams: list[Teams]`, or `Requirements.spatial`) — editable as
    repeatable rows. Each existing item becomes one row of child
    descriptors, recursing to whatever depth that item model actually has
    (same `visited`-based cycle guard as `_describe_nested_group`);
    `template_fields` is a blank row's descriptors, keyed with
    `ROW_INDEX_PLACEHOLDER` in place of a real index, for the client to
    clone when adding a new row."""
    item_fields = list(nested_class.model_fields.items())
    items = [item if isinstance(item, dict) else {} for item in (value or [])]
    rows = []
    for index, item in enumerate(items):
        row = [
            _describe_field(fn, fi.annotation, item.get(fn),
                             post_name=f'{post_name}.{index}.{fn}', visited=visited)
            for fn, fi in item_fields
        ]
        rows.append(row)
    template_fields = [
        _describe_field(fn, fi.annotation, None,
                         post_name=f'{post_name}.{ROW_INDEX_PLACEHOLDER}.{fn}', visited=visited)
        for fn, fi in item_fields
    ]
    return {
        'name': name, 'post_name': post_name, 'widget': 'list_group',
        'rows': rows, 'template_fields': template_fields,
        # Stashed for apply_metadata_form_submission — lets it rebuild a
        # row's fields using each field's *actual* existing value (needed
        # for a value-shape-dependent field like `location: Model | str`,
        # see _read_field's list_group branch) rather than re-deriving
        # descriptors blind with value=None, which only ever picks one
        # fixed branch of such a union regardless of what's really there.
        '_item_fields': item_fields, '_visited': visited, '_items': items,
    }


def _describe_field(name, annotation, value, post_name=None, visited=frozenset()):
    """Build one field descriptor, recursing into nested models/lists of
    models to whatever depth the schema actually has.

    `visited` is the set of model classes already open on the current
    recursion path (not a depth count) — the only thing that ever forces a
    nested-model or list-of-models field to fall back to read-only is the
    nested class already being in `visited`, i.e. an actual cycle (a model
    that, directly or through another model, nests itself). No current
    family's schema is cyclic, so in practice this never triggers; it
    exists purely so a future cyclic schema can't recurse forever instead
    of silently producing an enormous/broken form.
    """
    if post_name is None:
        post_name = name
    nested_classes = extract_base_model_classes(annotation)

    if nested_classes and is_list_annotation(annotation):
        nested_class = next(iter(nested_classes))
        if nested_class in visited:
            count = len(value) if isinstance(value, list) else 0
            return {'name': name, 'post_name': post_name, 'widget': 'readonly',
                    'summary': f'{count} item{"s" if count != 1 else ""} — edit via a new config submission'}
        return _describe_list_group(name, nested_class, value, post_name, visited | {nested_class})

    if nested_classes:
        nested_class = next(iter(nested_classes))
        if isinstance(value, dict) or value in (None, ''):
            if nested_class in visited:
                return {'name': name, 'post_name': post_name, 'widget': 'readonly',
                        'summary': 'edit via a new config submission'}
            return {'name': name, 'post_name': post_name, 'widget': 'group',
                     'children': _describe_nested_group(nested_class, value, post_name, visited | {nested_class})}
        # Validated as the non-model branch of a `Model | str` union.
        return {'name': name, 'post_name': post_name, 'widget': 'text', 'value': value}

    if is_dict_annotation(annotation):
        # A plain dict has no fixed sub-schema to recurse into, so there's
        # no cycle risk here at all — always a dict_group.
        return _describe_dict_group(name, value, post_name)

    scalar_or_list = _describe_scalar_or_list(annotation, value)
    if scalar_or_list is not None:
        return {'name': name, 'post_name': post_name, **scalar_or_list}

    return {'name': name, 'post_name': post_name, 'widget': _scalar_widget(annotation, value), 'value': value}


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


def _coerce_scalar(text):
    """Coerce one comma-split token to int, then float, else leave as a
    (stripped) string — used for a dict_group row's list value, which (unlike
    a brand-new key) has no declared schema type to follow, only whatever
    shape the existing list already had."""
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def _coerce_scalar_list(raw_text):
    return [_coerce_scalar(item.strip()) for item in raw_text.split(',') if item.strip()]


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


def _read_field(descriptor, post_data, existing_value):
    """Read one field's new value from POST data per its widget, keyed by
    `descriptor['post_name']`. Applies the same minimal-diff rule the
    original hand-written view used: don't create a brand-new metadata key
    for a field the admin left untouched and blank; do write it if it
    already has a key (including to clear it), or if the submitted value is
    non-empty.
    """
    widget = descriptor['widget']
    name = descriptor['post_name']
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
            new_val, child_changed = _read_field(child, post_data, child_existing)
            if child_changed:
                base[child['name']] = new_val
                changed = True
        if changed or had_key:
            return base, True
        return existing_value, False

    if widget == 'list_group':
        # The container always renders a "<post_name>.__present__" marker
        # when the field itself is shown (i.e. always, for a top-level
        # list-of-models field — this widget is never conditionally hidden),
        # so its absence means a forged/stripped submission, not "no rows".
        if post_data.get(f'{name}.__present__') is None:
            return existing_value, False
        row_marker = re.compile(rf'^{re.escape(name)}\.(\d+)\.__row__$')
        indices = sorted({
            int(m.group(1)) for key in post_data.keys()
            if (m := row_marker.match(key))
        })
        # Same minimal-diff rule as every other widget: a field with no
        # existing value and no rows submitted creates no new key (e.g. an
        # optional list-of-models field like IFAC's `inputs`/`outputs` that
        # was never set must not become `[]` just because the form rendered
        # its (empty) Add Row control).
        if not indices and not had_key:
            return existing_value, False
        existing_items = descriptor.get('_items', [])
        rows_out = []
        for index in indices:
            # Re-derive this row's field descriptors using that item's
            # *actual* existing value (falls back to None for a genuinely
            # new row past the existing items — e.g. one added via "Add
            # Row"). Using the real value matters for a field whose widget
            # shape depends on it — e.g. a dataset's
            # `location: DatasetLocation | str` renders as plain `text`
            # when the stored value is a string; re-deriving blind with
            # value=None would always pick the `group` branch instead,
            # producing POST keys ("location.system_type", ...) that don't
            # match what was actually rendered/submitted ("location"),
            # silently losing the field (see also _describe_list_group).
            existing_item = existing_items[index] if index < len(existing_items) else {}
            row = {}
            for field_name, field_info in descriptor['_item_fields']:
                child = _describe_field(
                    field_name, field_info.annotation, existing_item.get(field_name),
                    post_name=f'{name}.{index}.{field_name}', visited=descriptor['_visited'],
                )
                val, changed = _read_field(child, post_data, existing_item.get(field_name))
                if changed:
                    row[field_name] = val
            rows_out.append(row)
        return rows_out, True

    if widget == 'dict_group':
        # Same "<name>.__present__" guard as list_group: its absence means
        # a forged/stripped submission, not "the admin cleared every key".
        if post_data.get(f'{name}.__present__') is None:
            return existing_value, False
        row_marker = re.compile(rf'^{re.escape(name)}\.(\d+)\.__row__$')
        indices = sorted({
            int(m.group(1)) for key in post_data.keys()
            if (m := row_marker.match(key))
        })
        if not indices and not had_key:
            return existing_value, False
        new_dict = {}
        for index in indices:
            key = post_data.get(f'{name}.{index}.key', '').strip()
            if not key:
                continue  # a blank-key row (e.g. an unfilled Add Row) contributes nothing
            is_editable = post_data.get(f'{name}.{index}.__editable__') is not None
            is_list = post_data.get(f'{name}.{index}.__is_list__') is not None
            if is_editable and is_list:
                raw = post_data.get(f'{name}.{index}.value', '')
                new_dict[key] = _coerce_scalar_list(raw)
            elif is_editable:
                new_dict[key] = post_data.get(f'{name}.{index}.value', '').strip()
            else:
                # Read-only row (existing non-string value) — round-tripped
                # verbatim via its hidden JSON-encoded value, never re-typed
                # by the admin, so a save that doesn't touch this field
                # can't silently coerce a list/bool/number/nested dict to a
                # string.
                raw_json = post_data.get(f'{name}.{index}.json_value', '')
                try:
                    new_dict[key] = json.loads(raw_json)
                except (TypeError, ValueError):
                    continue  # tampered/corrupt — drop rather than crash
        return new_dict, True

    # text / textarea
    raw = post_data.get(name, '').strip()
    if raw or had_key:
        return raw, True
    return existing_value, False


def _restore_null_keys(before, after):
    """`after` with every key `before` stored as None, and `after` lacks, put
    back as None, at any depth (lists are matched item by item).

    The form rebuilds each field from the POST and leaves out a key whose
    input came back empty, so a key stored as null (as ingestion stores every
    unset optional field) would vanish on a save with no edits. A missing key
    and a null one mean the same thing, so restoring only nulls never changes
    the metadata's meaning: a value the user cleared is not restored, and a
    key that was never stored is not added."""
    if isinstance(before, dict) and isinstance(after, dict):
        restored = {key: _restore_null_keys(before[key], value) if key in before else value
                    for key, value in after.items()}
        for key, value in before.items():
            if value is None and key not in after:
                restored[key] = None
        return restored
    if isinstance(before, list) and isinstance(after, list):
        return ([_restore_null_keys(old, new) for old, new in zip(before, after)]
                + after[len(before):])
    return after


def apply_metadata_form_submission(meta: dict, schema_class, post_data) -> dict:
    """Reconstruct the metadata dict from submitted form data, using the same
    field descriptors `build_metadata_form_fields` would show for `meta`.

    `post_data` needs `.get(key, default='')` and `.keys()` (a Django
    `QueryDict` — i.e. the real `request.POST` — provides both). A field
    rendered read-only (only possible for an actually self-referential
    schema — see `_describe_field`) is left exactly as it already was, the
    same way a disabled HTML input is never submitted — there's no
    special-casing of specific field names here.

    Keys `meta` stores as None come back as None (`_restore_null_keys`), so
    submitting the form unchanged returns metadata equal to `meta`.
    """
    new_meta = dict(meta)
    descriptors = build_metadata_form_fields(meta, schema_class)
    for descriptor in descriptors['identity'] + descriptors['fields']:
        name = descriptor['name']
        existing = meta.get(name)
        new_val, changed = _read_field(descriptor, post_data, existing)
        if changed:
            new_meta[name] = new_val
    return _restore_null_keys(meta, new_meta)
