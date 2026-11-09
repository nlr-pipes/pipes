# ADR 0016 — Catalog Curation Lifecycle

**Date:** 2026-07-24
**Updated:** 2026-07-27, 2026-10-05, 2026-10-07, 2026-10-21, 2026-10-30, 2026-11-09
**Status:** Accepted (status storage, visibility, and the edit view are superseded by ADR 0020 — see note below each affected section)

---

## Context

Catalog items are created via the config intake flow (ADR 0005, ADR 0012): a user submits a
TOML/JSON/YAML config file containing `[[catalog_models]]` or `[[catalog_datasets]]` blocks, and
`_ingest_catalog_items()` creates `Entity` + `EntityVersion` + `CatalogItem` rows atomically.
The submitter is often not a catalog curator — they may be a modeler or data producer who knows
their tool or dataset but lacks the curation context to write a complete, accurate, and
standardized catalog entry.

There is no intermediate step between submission and public visibility. An item submitted via
config is immediately visible to everyone with access to any containing `Catalog`. This means
incomplete, inconsistently formatted, or inaccurate metadata goes live with no review.

PIPES needs a curation lifecycle: a mechanism for catalog admins to review submitted items, enrich
or correct their metadata, and explicitly mark them ready for public display. Items not yet curated
must be hidden from non-admin users.

---

## Decision

### 1. Curation Status

`CatalogItem` carries no curation status of its own. The authoritative curation status
lives entirely on a separate model, `CatalogCurationItem`, keyed on `(catalog, item)` —
curation is per-catalog, not a single global value on the item. See **ADR 0020** for the
full model definition and rationale; a `CatalogCurationItem` row is created automatically,
defaulting to `uncurated`, when an item is added to a catalog.

| Value | Label | Meaning |
|-------|-------|---------|
| `uncurated` | Uncurated | Default when an item is added to a catalog — not yet reviewed |
| `in_curation` | In Curation | Curator has begun reviewing |
| `curated` | Curated | Approved and visible to all eligible users, in this catalog |

**No status on `Entity` or `EntityVersion`.** The curation lifecycle is catalog-specific
(the same entity's `CatalogItem` can appear in multiple catalogs with different curation
states), so status belongs on `CatalogCurationItem`, not the generic domain layer.

**Rejection is implicit.** Items not advanced to `curated` remain `uncurated` or `in_curation`
and are invisible to non-admin users. There is no explicit `rejected` state — a declined item is
simply left in `uncurated` and the submitter can re-submit a corrected config.

---

### 2. `EntityVersion.metadata` Mutability

During curation, an admin may correct or enrich the item's metadata fields (name, description,
type, format, etc.). These edits update `EntityVersion.metadata` in place via `save()`. No new
`EntityVersion` row is created — curation is an enrichment step, not a new publication event.
The `version` counter and `is_current` flag are unchanged.

A curator who needs a full re-publication (e.g. the submitter re-submits a corrected config)
creates a new `CatalogItem` pointing to a new `EntityVersion` via the normal config intake flow.

---

### 3. Visibility Filter

`get_visible_catalog_items(user, kind, curated_only=True, catalog=None)` in
`pipes/catalog/utils.py` filters to curated items entirely via `CatalogCurationItem` —
see ADR 0020 §3-4 for the per-catalog join, the `catalog=` parameter, and the visibility
rule for an item that belongs to no catalog at all. When `curated_only=False`, all
statuses pass through — used exclusively by admin views.

Each calling view computes `is_admin` locally (as it does today) and passes
`curated_only=not is_admin`. This keeps admin-check logic in the view layer.

**`CatalogView` (landing page) always passes `curated_only=True`** regardless of user — the
public landing page shows only curated items even to superusers.

**`CatalogBrowseView`** filters `CatalogGroup.items` and `Catalog.items` against that
catalog's own `CatalogCurationItem` rows, applying the same `is_admin` logic.

---

### 4. Metadata Edit Page

`CatalogItemEditView` at:

```
GET/POST  /catalog/models/<pk>/edit/    → catalog_model_edit
GET/POST  /catalog/datasets/<pk>/edit/  → catalog_dataset_edit
```

The `kind` is passed as a URL extra-kwargs dict (`{'kind': 'catalog_model'}`) so a single view
class handles both item types.

**This view is metadata-only — it does not touch curation status.** Editing
`EntityVersion.metadata` is catalog-agnostic (an entity's metadata is the same regardless
of which catalogs reference it), so it stays entity-scoped here. Curation status is
per-catalog and is changed through a separate, catalog-scoped view,
`CatalogItemCurateView` (see ADR 0020 §5), reached from the catalog's own Manage page
rather than from this one.

**Access:** `LoginRequiredMixin` + 403 if the user's role on the item is below Admin
(level 5 — see ADR 0020 §1). The view resolves the item with `curated_only=False` so
admins can open items that aren't yet curated.

**GET:** Renders `catalog-item-edit.html` with the current `EntityVersion.metadata`
pre-populated into form fields.

**POST:** Updates `entity_version.metadata` in place; redirects to the item detail page.

**Schema-driven, not a hand-typed field list per kind.** The editable field set is derived at
request time from whichever Pydantic schema class validates this item's kind for its own family
(`get_catalog_schema_class(family, kind)` — the same resolution the detail page uses, ADR 0012
§3-4) via `build_metadata_form_fields(meta, schema_class)` in
`pipes/family/common/metadata_form.py`. A field added to any family's catalog schema becomes
editable automatically; nothing in `CatalogItemEditView` or `catalog-item-edit.html` is keyed on
a field name. Recursion rule:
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
  `pipes/catalog/static/js/metadata-form.js`, vanilla JS event-delegation + `cloneNode`, same
  convention as the catalog detail page's item-picker in `catalog-detail.html`). Rows are keyed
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

On submit, `apply_metadata_form_submission(meta, schema_class, request.POST)` reconstructs the
merged metadata dict from the same field descriptors the GET page rendered — a read-only field is
never read from POST regardless of what's submitted (defends against a forged POST key), and an
unchecked checkbox / blank field with no prior value creates no new key (minimal diff). The
result is then re-validated against `schema_class` through a disposable `BaseValidator` subclass
before saving — unlike the pre-schema-driven version, which wrote directly to
`EntityVersion.metadata` with no validation at all, so a required field already missing from a
legacy record is now a hard rejection with the same formatted error every other validator in the
app produces, not a silent write of still-invalid data. If no schema is resolvable (unregistered
family, or `Family`/`FamilyKind` rows not yet synced — see `sync_families`), the view refuses the
save with an explanatory error rather than silently skipping the metadata update.

Shared type-introspection helpers (`extract_base_model_classes`, `is_list_annotation`,
`is_dict_annotation`, `list_item_annotation`, `non_none_union_args`) live in
`pipes/family/common/schema_introspection.py`; `extract_base_model_classes`/`is_list_annotation`/
`is_dict_annotation` are also used by the detail page's `metadata_display.py` (ADR 0012 §12), so
the two surfaces can never disagree about a field's shape — `list_item_annotation` and
`non_none_union_args` are form-only (list-widget item typing and `Optional[...]` unwrapping,
respectively).

**Entry point:** Admin-only "Edit" item in the Actions dropdown on
`CatalogModelDetailView` and `CatalogDatasetDetailView`.

---

### 5. Status Badges

Status is surfaced as colour-coded badges across catalog UI surfaces:

| Status | Colour | Hex |
|--------|--------|-----|
| `uncurated` | Grey | `#626D72` |
| `in_curation` | Blue | `#0079C2` |
| `curated` | Green | `#7DA544` |

Badge placement — within a specific catalog's own pages, badges read that catalog's
`CatalogCurationItem.status` (see ADR 0020 §4); catalog-agnostic pages (the model/dataset
list and detail views) show no status badge at all, since there is no single status to
show outside a catalog context:
- **Detail pages** (`catalog-model-detail.html`, `catalog-dataset-detail.html`): no status
  badge — these pages are catalog-agnostic (ADR 0020 §4)
- **List views** (`catalog-model-list.html`, `catalog-dataset-list.html`): no Status
  column — catalog-agnostic (ADR 0020 §4)
- **Browse view** (`catalog-browse.html`): a small badge after the item name in both list
  and grid modes, shown only when `is_admin` is `True`, reading that catalog's
  `CatalogCurationItem.status`
- **Catalog detail page** (`catalog-detail.html`): a Status column in the Ungrouped Items
  and Grouped Items tables (both admin and non-admin variants), positioned before the
  Description column, reading that catalog's `CatalogCurationItem.status`

---

### 6. Access Control Summary

| Action | Required role |
|--------|--------------|
| View `curated` items (in this catalog) | Any user (including anonymous for public catalogs) |
| View `uncurated` / `in_curation` items (in this catalog) | Admin (level 5) on the catalog or entity |
| Open metadata edit page | Admin (level 5) |
| Save metadata edits | Admin (level 5) |
| Change curation status | Exact-match Curator — see ADR 0020 §1/§6 |

Role resolution for metadata/visibility actions follows the existing
`get_user_role_on_catalog_item()` hierarchy: CatalogGroup binding → Catalog binding →
Entity `UserResourceBinding`. Curation-status changes use a separate, exact-match
resolution (`user_can_curate`, ADR 0020 §1) that does not consult this hierarchy.

**Note:** On list views (`CatalogModelListView`, `CatalogDatasetListView`), `is_admin` is determined
by `user.is_superuser` only. Role-based admins (level 5 via `GroupResourceBinding`) are treated as
non-admins on list views because there is no single item to resolve the role against.

---

## Consequences

- `CatalogItem` carries no status field at all — curation status lives exclusively on
  `CatalogCurationItem`, keyed per `(catalog, item)` (ADR 0020 §3)
- `get_visible_catalog_items()` filters against `CatalogCurationItem`, with an optional
  `catalog=` parameter for per-catalog vs. OR-across-catalogs semantics; an item in no
  catalog at all is never visible under `curated_only=True` (ADR 0020 §4)
- `CatalogItemEditView` is metadata-only; curation status is changed through
  `CatalogItemCurateView` at a catalog-scoped URL (ADR 0020 §5)
- `EntityVersion.metadata` is intentionally mutable; curation edits update it in place without
  incrementing the version counter
- Structured sub-fields are not editable via the curation form — re-submission via config is
  the path for those changes
