# ADR 0026 — Catalog Config/Inventory Merge

**Date:** 2026-11-05
**Updated:** 2026-11-05
**Status:** Accepted

---

## Context

Prior to this ADR, `ConfigRecord`s destined for the catalog (`context_kind in
{catalog_model, catalog_dataset}`) had their own standalone list/create/update/delete
pages under `/catalog/configs/*` (`ConfigRecordListView` et al., `section == 'catalog'`
branch), separate from the `catalog_model_list`/`catalog_dataset_list` pages
(`CatalogModelListView`/`CatalogDatasetListView`) that show the resulting curated
`CatalogItem` inventory once ingested. A user working the intake pipeline for a model or
dataset had to navigate between two unrelated pages — one for configs still in draft/
validation, one for items already promoted into the catalog — with no single place to see
both a kind's in-progress intake and its settled inventory together.

Separately, `CatalogModelListView`/`CatalogDatasetListView` called
`get_visible_catalog_items(..., curated_only=not is_admin)`, meaning a non-admin,
RBAC-bound user could see only `curated`-status items — an uncurated item sitting in a
catalog they had access to was invisible to them even though their binding granted
visibility into the catalog itself.

---

## Decision

### 1. One page, two sections: Configs in Flight + Inventory

`CatalogModelListView`/`CatalogDatasetListView` (`pipes/catalog/views/`) each render two
sections on the same page (`catalog-model-list.html`/`catalog-dataset-list.html`):

- **Configs in Flight** — `ConfigRecord`s with `context_kind` matching the page's kind
  (`catalog_model`/`catalog_dataset`) and `status` in `{DRAFT, VALIDATED}` (i.e. not yet
  `SUBMITTED`), built by `_configs_in_flight(user, context_kind)` in each view module. For
  an authenticated non-superuser, the queryset is scoped to configs the user can reach via
  `UserResourceBinding` or `GroupResourceBinding` on the `ConfigRecord` itself (OR'd
  together); a superuser sees every in-flight config. Anonymous visitors see an empty list
  (the section's context key, `configs_in_flight`, is only populated when
  `user.is_authenticated`). Each row carries the record, its extracted display name(s)
  (§2), a `parse_failed` flag, and a `can_edit` flag true for a superuser or any user with
  Contributor+ (`min_level=2`) on the record. The template renders one table row per
  extracted model/dataset name, grouped (rowspan) under its parent config when a single
  config's content lists more than one.
- **Inventory** — the existing table of ingested `CatalogItem`s for that kind, sourced from
  `get_visible_catalog_items(user, kind, curated_only=False,
  require_approved_public=not user.is_authenticated)` (see §3). Each entry additionally
  carries `.curation_chips` (`pipes/catalog/utils.py:get_curation_chips`), one dict per
  `Catalog` the item belongs to (`catalog_id`, `catalog_name`, `status`, `status_label`),
  rendered as a "Catalogs & Curation Status" column alongside a new "Public" column
  (`CatalogItem.approved_public` — see §4).

### 2. Model/dataset name extraction: parse failure vs. empty draft

`pipes/catalog/config_intake.py:extract_model_names(record, kind)` best-effort-parses a
`ConfigRecord`'s raw, unvalidated `data` using the record's own declared `format`
(`parse_config_content`), then looks for a `catalog_models`/`catalog_datasets` list (default
family) or a `tools`/`datasets` list (`ifac` family) and pulls each entry's `display_name`
or `name`. It returns an `ExtractionResult(names, parse_failed)` with two distinct failure
semantics:

- **`parse_failed=True`** — the content failed to parse (parser exception, or
  `parse_config_content` returning errors). `names` falls back to `[record.name]`.
- **`parse_failed=False`, names falling back to `[record.name]`** — the content parsed
  cleanly but the content is not a dict, or no matching list key was found, or the list
  contained no entries with a usable name. This is a legitimately empty/incomplete draft,
  not a parse error.

`names` is therefore never empty in either case — the UI always has at least the record's
own name to render a row under — but only `parse_failed=True` triggers the "failed to parse"
UI treatment in `catalog-model-list.html`/`catalog-dataset-list.html`.

### 3. Inventory visibility: binding-based, not curation-status-gated

`get_visible_catalog_items`'s `curated_only` parameter (ADR 0012, ADR 0020, ADR 0025) is
passed `False` from both catalog list views, replacing the prior `not is_admin`. Any item in
a catalog the user has an RBAC binding into (catalog-wide, per-`CatalogGroup`, or via
`CatalogUngroupedScope`) is now visible in the Inventory regardless of its
`CatalogCurationItem.status` — `uncurated`/`in_curation` items are no longer hidden from a
non-admin bound user. `require_approved_public` (ADR 0025) is still passed as
`not user.is_authenticated`, so this change only affects authenticated, RBAC-bound
visibility; an anonymous visitor still sees only `curated` AND `approved_public` items,
unaffected by this ADR. Admin-only call sites elsewhere in the catalog app
(`CatalogDetailView`, `CatalogItemEditView`, `CatalogCurationView`, etc.) are untouched —
this ADR changes only the two inventory list views' own call.

### 4. `CatalogItem.approved_public` is global, not per-catalog

The Inventory table's new "Public" column reads `CatalogItem.approved_public` — a boolean
field on `CatalogItem` itself (`pipes/catalog/models.py`), not on `CatalogCurationItem`.
`approved_public`/`published_by`/`published_at` are global to the item: an item approved for
public is public regardless of which catalog it is being viewed through, in contrast to
`CatalogCurationItem.status`/`.note`/`.curated_by`/`.curated_at`, which stay strictly
per-catalog (an item curated in one catalog is not thereby curated in another catalog that
also contains it). The "Catalogs & Curation Status" column, by contrast, is genuinely
per-catalog — it lists one chip per `Catalog` the item belongs to, each with that catalog's
own `status` (§1, via `get_curation_chips`).

### 5. `catalog_config_record_*` routes retired

`pipes/config/urls.py` no longer defines `catalog/configs/`,
`catalog/configs/create/`, `catalog/configs/<int:pk>/`, or
`catalog/configs/<int:pk>/delete/` (formerly named `catalog_config_record_list`,
`catalog_config_record_create`, `catalog_config_record_update`,
`catalog_config_record_delete`) — those URL names no longer resolve. Only the
`myspace_config_record_*` equivalents remain, serving both the myspace config list and the
catalog pages' own links into config create/update (e.g. the catalog list pages' "+ New
Model/Dataset Config" buttons link to `myspace_config_record_create?kind=catalog_model|
catalog_dataset`). `ConfigRecordListView`/`CreateView`/`UpdateView`/`DeleteView` no longer
branch on a `section == 'catalog'` case; they serve only the myspace surface. The catalog
left sidebar (`catalog-left-sidebar.html`) no longer has a "Sources" section, since its one
entry point (a link to the retired catalog config list) no longer exists.

---

## Consequences

- A user who could see a catalog (RBAC-bound at any scope) now sees every item in it in the
  Inventory table regardless of curation status, not just `curated` ones — a deliberate
  widening of non-admin visibility described in §3. Curation workflow pages
  (`CatalogCurationView`, `CatalogItemCurateView`, ADR 0020–0022) are the only place curation
  status itself is changed; this ADR does not alter who may change it, only who may see it
  listed.
- There is no longer a page dedicated solely to catalog-bound configs in draft/validated
  state — that information now only exists as the "Configs in Flight" section of the
  corresponding kind's catalog list page. A config whose `context_kind` is
  `catalog_model`/`catalog_dataset` is still edited via the same
  `myspace_config_record_update` view/template used for every other config kind; only the
  catalog-specific list/create/delete routes were retired, not the editing flow itself.
- `pipes/catalog/config_intake.py` is a new module; its one function,
  `extract_model_names`, is reused unchanged by both `CatalogModelListView` and
  `CatalogDatasetListView` (passing `catalog_model`/`catalog_dataset` respectively).
- `pipes/config/tests/test_config_list.py` asserts the retired route names
  (`catalog_config_record_list`, `catalog_config_record_create`) no longer resolve
  (`reverse()` raises `NoReverseMatch`).
- No new models or migrations — `curated_only=False` and the Configs-in-Flight query are
  both read-time changes; `CatalogItem.approved_public` already existed (ADR 0023,
  migration `0009_move_approved_public_to_catalog_item.py`) and is only newly surfaced in
  this UI, not newly added.
