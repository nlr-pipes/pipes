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
  - A field whose type is a single nested Pydantic model is editable one
    level deep: each of *that* model's own scalar/list-of-scalar fields
    becomes an editable sub-field; anything deeper (a nested model, or a
    list of nested models) inside it is shown read-only.
  - A field whose type is a plain `dict` (no fixed sub-schema — e.g.
    `other`, a model's/dataset's `location`/`schema_info` under the default
    family, or a nested model's own `misc` field under IFAC) is editable as
    repeatable key/value rows (`dict_group` widget), at **any** depth — a
    flat key/value dict has no further structure to cap, so unlike `group`
    and `list_group` this is never forced read-only just for being nested
    inside a row or another group. Each existing key whose value is a
    string (or unset) is fully editable, key and value both, and a new key
    can always be added via Add Row — new values are always stored as
    plain strings, never type-guessed. A key whose existing value is
    something else (bool, number, list, nested dict) is shown read-only
    (its real value, JSON-encoded, round-trips through a hidden input) —
    not editable as text, but still removable like any row.
  - A field whose type is `Model | str` (e.g. IFAC's dataset `location`) is
    edited as the structured group when the stored value is a dict, or as
    plain text when it validated as the string branch.
  - A field whose type is a list of nested models (e.g. `teams`,
    `expected_scenarios`, or `requirements.spatial` under IFAC's
    `Requirements`) is editable as a repeatable set of rows — one mini-form
    per item, each row exposing that item model's own scalar/list-of-scalar
    fields (same one-level-deep rule as a single nested model) with Add Row
    / Remove Row. This is allowed at the top level *and* one level inside a
    single-nested-model group (so a group's own list-of-models field is
    still editable), but not inside a row's own fields — a list-of-models
    field found there stays read-only, so rows can never nest inside rows.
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

from pipes.family.common.schema_introspection import (
    extract_base_model_classes, is_dict_annotation, is_list_annotation, list_item_annotation,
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


def _describe_nested_group(nested_class, value, post_name, depth):
    """One level of a single nested Pydantic model: each of its own fields
    becomes a child descriptor, classified the same way a top-level field
    would be, except a nested model or a row's own fields are read-only
    (depth cap — see `_describe_field`)."""
    value = value if isinstance(value, dict) else {}
    children = []
    for child_name, child_info in nested_class.model_fields.items():
        child_value = value.get(child_name)
        children.append(_describe_field(
            child_name, child_info.annotation, child_value,
            post_name=f'{post_name}.{child_name}', depth=depth + 1,
        ))
    return children


def _describe_dict_group(name, value, post_name):
    """A field whose type is a plain `dict` with no fixed sub-schema (e.g.
    `other`, a nested model's own `misc`, or `requirements` under the
    default family) — editable as repeatable key/value rows, at any depth
    (there's nothing further to cap: a flat dict has no structure beyond
    its own keys). Each existing key becomes one row: a string value (or
    unset) is a plain editable text row; any other value shape (bool,
    number, list, nested dict/object) is shown read-only but still
    removable, round-tripped verbatim via a hidden JSON-encoded input so a
    save that doesn't touch this field can't silently corrupt it."""
    value = value if isinstance(value, dict) else {}
    rows = []
    for key, val in value.items():
        if val is None or isinstance(val, str):
            rows.append({'key': key, 'editable': True, 'value': val or ''})
        else:
            rows.append({'key': key, 'editable': False, 'json_value': json.dumps(val)})
    return {'name': name, 'post_name': post_name, 'widget': 'dict_group', 'rows': rows}


def _describe_list_group(name, nested_class, value, post_name, depth):
    """A field whose type is a list of nested Pydantic models (e.g.
    `teams: list[Teams]`, or `Requirements.spatial`) — editable as
    repeatable rows. Each existing item becomes one row of child
    descriptors (described at `depth + 1`, same rule as a single nested
    model's children); `template_fields` is a blank row's descriptors,
    keyed with `ROW_INDEX_PLACEHOLDER` in place of a real index, for the
    client to clone when adding a new row. Once `depth + 1` exceeds the
    caps below, a row's own nested-model/list-of-models fields fall back
    to read-only — no current schema's row-item model nests that deep, but
    the cap still holds if one ever does."""
    item_fields = list(nested_class.model_fields.items())
    rows = []
    for index, item in enumerate(value or []):
        item = item if isinstance(item, dict) else {}
        row = [
            _describe_field(fn, fi.annotation, item.get(fn),
                             post_name=f'{post_name}.{index}.{fn}', depth=depth + 1)
            for fn, fi in item_fields
        ]
        rows.append(row)
    template_fields = [
        _describe_field(fn, fi.annotation, None,
                         post_name=f'{post_name}.{ROW_INDEX_PLACEHOLDER}.{fn}', depth=depth + 1)
        for fn, fi in item_fields
    ]
    return {
        'name': name, 'post_name': post_name, 'widget': 'list_group',
        'rows': rows, 'template_fields': template_fields,
        # Stashed for apply_metadata_form_submission — lets it rebuild a
        # row's fields without re-deriving them from the annotation again.
        '_item_fields': item_fields, '_depth': depth,
    }


# How many levels of nested-*model* grouping (fixed-schema, i.e. `group` and
# `list_group`) are editable below the top-level schema fields (depth 0).
# depth 1 = inside one group or one list_group's row; depth 2 = inside two
# (e.g. a row inside a group, or a group inside a group) — always read-only,
# same cap `metadata_display.py` effectively has for display. A
# list-of-models field is allowed through depth 1 (so a group's own
# list-of-models child, like `requirements.spatial`, is still editable) but
# not at depth 2 (no rows nested inside rows, and no rows nested two groups
# deep). Plain `dict` fields (`dict_group`) are NOT subject to this cap —
# see `_describe_dict_group` — because a flat key/value dict has no further
# fixed structure to protect against.
_MAX_GROUP_DEPTH = 1
_MAX_LIST_GROUP_DEPTH = 1


def _describe_field(name, annotation, value, post_name=None, depth=0):
    if post_name is None:
        post_name = name
    nested_classes = extract_base_model_classes(annotation)

    if nested_classes and is_list_annotation(annotation):
        if depth > _MAX_LIST_GROUP_DEPTH:
            count = len(value) if isinstance(value, list) else 0
            return {'name': name, 'post_name': post_name, 'widget': 'readonly',
                    'summary': f'{count} item{"s" if count != 1 else ""} — edit via a new config submission'}
        nested_class = next(iter(nested_classes))
        return _describe_list_group(name, nested_class, value, post_name, depth)

    if nested_classes:
        if isinstance(value, dict) or value in (None, ''):
            if depth > _MAX_GROUP_DEPTH:
                # A nested model found past the depth cap (e.g. already
                # inside another group, or inside a row) — stop recursing,
                # same as a list-of-models found past its own cap.
                return {'name': name, 'post_name': post_name, 'widget': 'readonly',
                        'summary': 'edit via a new config submission'}
            nested_class = next(iter(nested_classes))
            return {'name': name, 'post_name': post_name, 'widget': 'group',
                     'children': _describe_nested_group(nested_class, value, post_name, depth)}
        # Validated as the non-model branch of a `Model | str` union.
        return {'name': name, 'post_name': post_name, 'widget': 'text', 'value': value}

    if is_dict_annotation(annotation):
        # No depth cap: a plain dict has no fixed sub-schema to go deeper
        # into, so there's nothing further to protect against by making it
        # read-only — unlike `group`/`list_group`, which cap because their
        # *children* could themselves be arbitrarily nested models.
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
        rows_out = []
        for index in indices:
            row = {}
            for field_name, field_info in descriptor['_item_fields']:
                child = _describe_field(
                    field_name, field_info.annotation, None,
                    post_name=f'{name}.{index}.{field_name}', depth=descriptor['_depth'] + 1,
                )
                val, changed = _read_field(child, post_data, None)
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
            if is_editable:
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


def apply_metadata_form_submission(meta: dict, schema_class, post_data) -> dict:
    """Reconstruct the metadata dict from submitted form data, using the same
    field descriptors `build_metadata_form_fields` would show for `meta`.

    `post_data` needs `.get(key, default='')` and `.keys()` (a Django
    `QueryDict` — i.e. the real `request.POST` — provides both). A field
    rendered read-only (a list of nested models found below the top level,
    or anything found two levels deep) is left exactly as it already was,
    the same way a disabled HTML input is never submitted — there's no
    special-casing of specific field names here.
    """
    new_meta = dict(meta)
    descriptors = build_metadata_form_fields(meta, schema_class)
    for descriptor in descriptors['identity'] + descriptors['fields']:
        name = descriptor['name']
        existing = meta.get(name)
        new_val, changed = _read_field(descriptor, post_data, existing)
        if changed:
            new_meta[name] = new_val
    return new_meta
