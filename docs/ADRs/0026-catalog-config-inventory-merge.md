# ADR 0026 — Catalog Config/Inventory Merge

**Date:** 2026-11-05
**Updated:** 2026-11-06, 2026-11-09, 2026-11-22, 2026-11-23, 2026-12-04, 2026-12-09, 2026-12-16
**Status:** Accepted

---

## Context

Prior to this ADR, `ConfigRecord`s destined for the catalog (`context_kind in
{catalog_model, catalog_dataset}`) had their own standalone list/create/update/delete
pages under `/catalog/configs/*` (`ConfigRecordListView` et al., `section == 'catalog'`
branch), separate from the `mycatalog_model_list`/`mycatalog_dataset_list` pages
(`CatalogModelListView`/`CatalogDatasetListView`) that show the resulting inventory once ingested. A user working the intake pipeline for a model or
dataset had to navigate between two unrelated pages — one for configs still in draft/
validation, one for items already promoted into the catalog — with no single place to see
both a kind's in-progress intake and its settled inventory together.

Both views show one page per kind with the user's in-progress intake alongside the settled
inventory (ADR 0029 §9 specifies the inventory content).

---

## Decision

### 1. One page, two sections: Configs in Flight + Inventory

`CatalogModelListView`/`CatalogDatasetListView` (`pipes/catalog/views/`) each render two
sections on the same page (`catalog-model-list.html`/`catalog-dataset-list.html`). The
section headings use the active family's singular kind label (`kind_labels_singular`, e.g.
"Model" or GSC's "Tool"): "<Label> Configs" for Configs in Flight and "<Label> Ingested"
for Inventory, so the model page reads "Model Configs" / "Model Ingested" and the dataset
page "Dataset Configs" / "Dataset Ingested".

- **Configs in Flight** — `ConfigRecord`s with `context_kind` matching the page's kind
  (`catalog_model`/`catalog_dataset`) and `status` in `{DRAFT, VALIDATED}` (i.e. not yet
  `SUBMITTED`), built by `configs_in_flight(user, context_kind, params)` in `pipes/catalog/helpers/config_intake.py`, shared by both views and paged by config record, 15 per page, through the `draft_page` query parameter (the Inventory keeps `page`). For
  an authenticated non-superuser, the queryset is scoped to configs the user can reach via
  `UserResourceBinding` or `GroupResourceBinding` on the `ConfigRecord` itself (OR'd
  together); a superuser sees every in-flight config. Both list views require login, so an
  anonymous visitor is redirected to the login page. Each row carries the record, its extracted display name(s)
  (§2), a `parse_failed` flag, and a `can_edit` flag true for a superuser or any user with
  Contributor+ (`min_level=2`) on the record. The template renders one table row per
  extracted model/dataset name, grouped (rowspan) under its parent config when a single
  config's content lists more than one.
- **Inventory** — one row per master the viewer can see, built by `pipes/catalog/helpers/list_entries.py:build_list_entries`. Each
  logged-in row carries status chips, one per catalog copy the viewer can see
  (`pipes/catalog/helpers/visibility.py:catalog_chips_by_entity`; `catalog_id`, `catalog_name`,
  `status`, `status_label`, Approved Public, Archived/Master retired badges), rendered as a
  "Catalogs & Curation Status" column. The name links to the master page, or straight to the
  catalog copy when the viewer is not bound to the entity and exactly one copy is visible
  (ADR 0029 §9).
  The rows are sorted by a column and split into pages on the server (no JavaScript library):
  the default order is newest first (`Created`, descending), and the query parameters `sort`
  (`name`, `type` — the Type/Format column —, `version` (datasets), `public`, `created`) and
  `dir` (`asc`/`desc`) choose another; an unknown value falls back to the default. Ties break
  on name. Clicking a column header (`partials/list-sort-th.html`) sorts by it, and a second
  click flips the direction. `helpers/list_entries.py` holds `parse_sort`, `sort_entries`,
  `sort_links` and `paginate`: 25 rows per page (`PAGE_SIZE`), `page` clamped to a valid
  number, and the pagination links (`partials/list-pagination.html`) carry the search, filter,
  view and sort parameters. The heading count and the filter pills use the whole list, and a
  "Showing x–y of n" line sits above the table. Both the list and the grid view page the same way.

### 2. Model/dataset name extraction: parse failure vs. empty draft

`pipes/catalog/helpers/config_intake.py:extract_model_names(record, kind)` best-effort-parses a
`ConfigRecord`'s raw, unvalidated `data` using the record's own declared `format`
(`parse_config_content`), then looks for a `catalog_models`/`catalog_datasets` list (default
family) or a `tools`/`datasets` list (`gsc` family) and pulls each entry's `display_name`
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

### 3. Inventory visibility

Inventory visibility follows ADR 0029 §8–§9: a logged-in viewer sees a master row when they are
bound to the `Entity` or can see at least one catalog copy. An RBAC-bound viewer also sees an
in-progress copy (no live version) as status only. The list pages require login; anonymous visitors
reach public items through Browse and the item pages (ADR 0025).

### 4. Approved Public is per catalog item

The "Public" state shown in a status chip is the copy's own `CatalogItem.approved_public`
(ADR 0023, ADR 0029 §1). The same entity can be public in one catalog and not in another.

### 5. `catalog_config_record_*` list route retired; per-kind create/update/delete routes added

The standalone `catalog_config_record_list` page (`catalog/configs/`) has no route; its create/update/delete
URL names (`catalog_config_record_*`) do not resolve. `ConfigRecordListView` serves only the
myproject config list (`myproject_config_record_list`, `section == 'myproject'`).

`pipes/config/urls.py` defines per-kind create/update/delete routes that reuse the same
`ConfigRecordCreateView`/`UpdateView`/`DeleteView` classes:

- `catalog/models/configs/create/` → `mycatalog_model_config_record_create`
- `catalog/models/configs/<int:pk>/` → `mycatalog_model_config_record_update`
- `catalog/models/configs/<int:pk>/delete/` → `mycatalog_model_config_record_delete`
- `catalog/datasets/configs/create/` → `mycatalog_dataset_config_record_create`
- `catalog/datasets/configs/<int:pk>/` → `mycatalog_dataset_config_record_update`
- `catalog/datasets/configs/<int:pk>/delete/` → `mycatalog_dataset_config_record_delete`

`_section_from_request` (`pipes/config/views/ConfigRecordListView.py`) resolves a request's
section from its resolved URL name prefix: `mycatalog_model_` → `'mycatalog_model'`,
`mycatalog_dataset_` → `'mycatalog_dataset'`, `myproject_` → `'myproject'`. `ConfigRecordUpdateView`
and `ConfigRecordDeleteView` each hold a small `section → URL name` lookup
(`_update_url`/`_list_url`/`_delete_url`) so every redirect, the Cancel button, the Delete
confirmation form, and the breadcrumb/left-sidebar choice resolve to the section the request
actually came in on, rather than always falling back to the myproject routes. The Configs in
Flight "Edit / Submit" link and the catalog list pages' "+ New Model/Dataset Config" button
both link to the matching `mycatalog_model_config_record_*`/`mycatalog_dataset_config_record_*`
route for that kind (not `myproject_config_record_create`). `config-record-update.html` and
`config-record-create.html` render the catalog left sidebar
(`catalog-left-sidebar.html`) and a Catalog → Models/Datasets breadcrumb when `section` is
`mycatalog_model`/`mycatalog_dataset`, the myproject sidebar/breadcrumb otherwise. The catalog
left sidebar has no "Sources" section; `catalog-left-sidebar.html`'s Models/Datasets links highlight
active based on any URL name containing `catalog_model`/`catalog_dataset`, not an exact-name
match, so they stay highlighted while editing a config under the new per-kind routes.

Submitting a `catalog_model`/`catalog_dataset` config redirects to that kind's own list page
(`mycatalog_model_list`/`mycatalog_dataset_list`) on success — the user lands back on the
list page, where the new master appears for its owner.

### 6. Submitting is idempotent

`ConfigRecordUpdateView.post`'s submit action checks `record.status == SUBMITTED` before
doing any parsing or validation work, for every `context_kind` (not just
`catalog_model`/`catalog_dataset`): if the record is already submitted, the view redirects
back to the record's own update page with an informational message and does not re-run
`_ingest_catalog_items` (or any of the other per-kind ingestion branches). This guards against a replayed submit POST (e.g. a browser back-button resubmit) re-running
ingestion and creating a second `Entity`/`EntityVersion` for the same config. The guard before
ingestion requires `status == VALIDATED` exactly.

### 7. Master delete

Deleting a catalog master (`CatalogMasterDeleteView`) follows ADR 0029 §5: a master held by any
catalog copy is retired rather than deleted; otherwise it is deleted.

---

## Consequences

- The curation workflow (the catalog's Manage page and `CatalogItemActionView`, ADR 0020–0022,
  ADR 0029) is the only place curation status changes; this ADR does not alter who may change it.
- Catalog-bound configs in draft/validated state appear only in the "Configs in Flight" section of
  the corresponding kind's list page. They are edited through `ConfigRecordUpdateView` /
  `config-record-update.html`, reached via `mycatalog_model_config_record_update` /
  `mycatalog_dataset_config_record_update` (§5); only the URL and the section-dependent chrome
  (breadcrumb, sidebar, redirects) differ from the myproject surface.
- Resubmitting an already-`SUBMITTED` config (§6) is a safe no-op for every `context_kind`.
- `pipes/catalog/helpers/config_intake.py:extract_model_names` is shared by both list views.
- `pipes/config/tests/test_config_list.py` asserts the retired route names
  (`catalog_config_record_list`, `catalog_config_record_create`) do not resolve (`reverse()`
  raises `NoReverseMatch`).
