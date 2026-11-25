# ADR 0016 — Catalog Curation Lifecycle

**Date:** 2026-07-24
**Updated:** 2026-07-27, 2026-10-05, 2026-10-07, 2026-10-21, 2026-10-30, 2026-11-09, 2026-11-22, 2026-11-23, 2026-11-24
**Status:** Accepted. Status values, storage, visibility and the edit surfaces are specified by ADR 0029; the schema-driven metadata form (§4) is current.

---

## Context

Catalog items are created via the config intake flow (ADR 0005, ADR 0012): a user submits a
TOML/JSON/YAML config file containing `[[catalog_models]]` or `[[catalog_datasets]]` blocks, and
`_ingest_catalog_items()` creates `Entity` + `EntityVersion` masters atomically (ADR 0029 §4).
The submitter is often not a catalog curator — they may be a modeler or data producer who knows
their tool or dataset but lacks the curation context to write a complete, accurate, and
standardized catalog entry.

Incomplete, inconsistently formatted, or inaccurate metadata must not go live without review.
PIPES has a curation lifecycle: catalog curators review an item's pending copy in a catalog,
enrich or correct its metadata, and release it. Until a version is curated, viewers see no live
copy of it.

---

## Decision

### 1. Curation Status

Curation status is stored on each per-catalog `CatalogItem` row (`CatalogItem.status`). The
values, transitions, and the live/pending copies are specified in **ADR 0029 §1–§3**:

| Value | Label | Meaning |
|-------|-------|---------|
| `curation_required` | Curation Required | Added to the catalog; not yet picked up |
| `in_curation` | In Curation | A Curator is reviewing the pending copy |
| `version_curated` | Version Curated | The pending copy was released as the live copy |

There is no status on `Entity` or `EntityVersion`. The master's displayed status is always
Version Initialized, derived from the kind.

**Rejection is implicit.** A version that won't be approved stays where it is, its pending
changes are discarded, or a catalog Admin removes the item (ADR 0029 §3, §5). There is no
`rejected` state.

---

### 2. Metadata Mutability

The master's `EntityVersion.metadata` is edited in place by the entity's owners; no new
`EntityVersion` row is created and the `version` counter and `is_current` flag are unchanged. A
catalog's pending copy is edited in place on the catalog item page by a Curator. The live copy
changes only when the pending copy is released (ADR 0029 §2–§4).

---

### 3. Visibility

Visibility rules are in ADR 0029 §8 and `pipes/catalog/helpers/visibility.py`.

---

### 4. Schema-Driven Metadata Form

Two surfaces use the same form and validation: the master edit page
(`CatalogMasterEditView`, `mycatalog_model_master_edit` / `mycatalog_dataset_master_edit`, for
`Entity`-bound Editor+ users) and the pending-copy form on the catalog item page
(`CatalogItemActionView`, `catalog_item_action`, for Curators). Both go through
`apply_and_validate_metadata` in `pipes/catalog/helpers/metadata_submission.py`.

**Schema-driven, not a hand-typed field list per kind.** The editable field set is derived at
request time from whichever Pydantic schema class validates this item's kind for its own family
(`get_catalog_schema_class(family, kind)` — the same resolution the detail page uses, ADR 0012
§3-4) via `build_metadata_form_fields(meta, schema_class)` in
`pipes/family/helpers/metadata_form.py`. A field added to any family's catalog schema becomes
editable automatically; nothing in the form views or templates is keyed on a field name. Recursion rule:
- Every scalar field (str/int/float/bool) and every list of scalars is editable — widget chosen
  from the field's declared type (checkbox for `bool`, including an `Optional[bool]` union;
  number for `int`/`float`, including `Optional`; a one-item-per-line textarea for a list; a long
  textarea for a long string; otherwise a text input).
- A field whose type is a single nested Pydantic model (e.g. a dataset's `location`,
  `temporal_info`, `source_code`; a model's `maturity`; `general_data_description` inside an
  `Input`/`Output` row) is editable **recursively, to whatever depth that model actually has** —
  not a fixed depth cap. Each of that nested model's own fields becomes an editable sub-field
  (POST key `<field>.<subfield>`, e.g. `maturity.software_license`), and if one of *those* fields
  is itself a nested model (e.g. `general_data_description.schema_info`), it recurses again, and
  so on. The only thing that ever stops this and falls back to a read-only "edit via a new config
  submission" placeholder is `_describe_field`'s `visited` set detecting an actual cycle — the
  same model class already open earlier on the current path, meaning the schema is genuinely
  self-referential. No current family's schema is cyclic, so in practice nothing on this page is
  ever read-only for depth reasons; `visited` exists purely so a future cyclic schema can't hang
  the form instead of just not rendering one branch of it.
- A field whose type is a plain `dict` with no fixed sub-schema (`other`; `requirements` under
  the default family; a nested model's own `misc` field under IFAC, e.g.
  `requirements.spatial.0.misc`; `config.model_options` under IFAC's `ConfigSchema`) is editable
  as repeatable key/value rows (`dict_group` widget, `build_metadata_form_fields`'s
  `_describe_dict_group`) — a flat key/value dict can't cycle, so it has no `visited` check at
  all. Each existing key whose value is a string (or unset) is a real editable row (key input +
  value input); a key whose existing value is a list of scalars (e.g.
  `requirements.model_years: [2026, 2030, 2035, 2040, 2050]`) is also a real editable row, as a
  single comma-separated text input (`row.is_list`, a hidden `<field>.<index>.__is_list__`
  marker), reparsed on save and each item re-coerced int-then-float-else-string
  (`_coerce_scalar_list`) — the one deliberate exception to "new/edited values are always plain
  strings" below, since an *existing* list value already carries a definite element shape to
  preserve, unlike a brand-new key typed from scratch. A key whose existing value is anything
  else (bool, number, nested dict, or a list that isn't all-scalars) is shown as a disabled input
  but still removable, round-tripped verbatim through a hidden JSON-encoded field so a save that
  doesn't touch that key can't silently coerce it to a string.
  New keys are always added as plain strings — there's no type-guessing on save. An empty/unset
  dict field still renders its Add Entry control (same `<field>.__present__` /
  `<field>.<index>.__row__` marker convention as `list_group`, reusing the same JS in
  `pipes/catalog/static/js/metadata-form.js`), so a previously-empty field like
  `config.model_options` can have its first key added directly, rather than dead-ending on a
  "No fields yet — add via a new config submission" message.
- A field whose type is a list of nested models (`teams`, `expected_scenarios`, IFAC's
  `inputs`/`outputs`, `requirements.spatial`/`requirements.temporal`/`requirements.environment`
  under IFAC's `Requirements`, or `general_data_description.examples` three levels into
  `inputs`/`outputs`) is editable as repeatable rows (`list_group` widget), at whatever depth it's
  found — same unbounded, `visited`-guarded recursion as a single nested model. Each existing
  item is one row of child field descriptors, with an Add Row control and a client-side-cloned
  blank-row `<template>` (`pipes/catalog/templates/partials/metadata-form-field.html`,
  `pipes/catalog/static/js/metadata-form.js`, vanilla JS event-delegation + `cloneNode`). Rows are keyed
  `<field>.<index>.<subfield>` (e.g. `teams.0.organization`, `requirements.spatial.0.extent`);
  each row carries a `<field>.<index>.__row__` marker and the field itself carries a
  `<field>.__present__` marker, so the server can tell "zero rows submitted" apart from "field
  never rendered / submission stripped" (the latter leaves the stored value untouched rather than
  wiping it to `[]`). Removing a row client-side is simply removing its DOM node — nothing else
  needs to track the deletion, since the server only reconstructs whichever row indices are
  actually present at submit time.

  Rebuilding a submitted row reuses that row's *actual existing value* per field (stashed as
  `_items` on the descriptor, built alongside `rows`/`template_fields` in
  `_describe_list_group`) rather than re-deriving descriptors blind with `value=None` — this
  matters for a field whose widget shape genuinely depends on its value, like a dataset's
  `location: DatasetLocation | str` (editable as plain text when the stored value is a string,
  as a structured group when it's a dict): re-deriving with no value always picked one fixed
  branch of such a union regardless of what was actually there, producing POST keys that didn't
  match what the GET page had rendered and silently dropping the field on save. A genuinely new
  row (past the existing items, added via "Add Row") still falls back to deriving from the blank
  template, since it has no real value yet.
- `description` is `str` under the default family but `list[str]` under IFAC's `ToolSchema`; when
  it's list-shaped it's editable as a one-paragraph-per-line textarea like any other list field,
  not specially disabled.

On submit, `apply_metadata_form_submission(meta, schema_class, request.POST)` (called by `apply_and_validate_metadata`) reconstructs the
merged metadata dict from the same field descriptors the GET page rendered — a read-only field is
never read from POST regardless of what's submitted (defends against a forged POST key), and an
unchecked checkbox / blank field with no prior value creates no new key (minimal diff). A key
the stored metadata holds as null (ingestion stores every unset optional field that way) stays
null when its input comes back empty (`_restore_null_keys`), so submitting the form unchanged
returns metadata equal to what was stored and leaves its fingerprint as it was. A value the user
clears is still removed. The
result is then re-validated against `schema_class` through a disposable `BaseValidator` subclass
before saving. A required field missing from the record is a hard rejection with the same
formatted error every other validator in the app produces. If no schema is resolvable (unregistered
family, or `Family`/`FamilyKind` rows not yet synced — see `sync_families`), the view refuses the
save with an explanatory error rather than silently skipping the metadata update.

Shared type-introspection helpers (`extract_base_model_classes`, `is_list_annotation`,
`is_dict_annotation`, `list_item_annotation`, `non_none_union_args`) live in
`pipes/family/helpers/schema_introspection.py`; `extract_base_model_classes`/`is_list_annotation`/
`is_dict_annotation` are also used by the detail page's `metadata_display.py` (ADR 0012 §12), so
the two surfaces can never disagree about a field's shape — `list_item_annotation` and
`non_none_union_args` are form-only (list-widget item typing and `Optional[...]` unwrapping,
respectively).

### 5. Status Badges

Status is shown as colour-coded badges on the catalog item page, the Manage page cards, the
Models/Datasets lists (one chip per visible catalog copy), and Browse:

| Status | Colour | Hex |
|--------|--------|-----|
| `curation_required` | Grey | `#626D72` |
| `in_curation` | Blue | `#0079C2` |
| `version_curated` | Green | `#7DA544` |

---

### 6. Access Control Summary

Who may edit the master, edit the pending copy, change status, approve for public, archive and
add items is tabulated in ADR 0029 §7. Curation-status changes use `user_can_curate_item`:
Curator or Admin at the item's scope (catalog, its group, or the ungrouped section).

---

## Consequences

- Curation status lives on `CatalogItem.status`, one row per `(catalog, entity)` (ADR 0029 §1)
- The master and each catalog's pending copy are edited in place; the live copy changes only
  through a curation release
- One schema-driven form serves both edit surfaces
