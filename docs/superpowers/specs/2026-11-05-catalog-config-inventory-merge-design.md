# Catalog Model/Dataset Page Merge: Configs-in-Flight + Inventory

**Status:** Draft
**Date:** 2026-11-05

## Intent and why

Today a user tracking a model or dataset from draft config through to a published catalog item has to jump between two disconnected pages: the config list (`/catalog/configs/`, showing all catalog-destined `ConfigRecord`s regardless of kind) and the catalog item list (`/catalog/models/` or `/catalog/datasets/`, showing only already-curated items). There is no link in either direction — a submitted config gives no pointer to the `CatalogItem` it produced, and the catalog list gives no visibility into what's still in progress for that kind.

This merges the config lifecycle directly into `catalog_model_list` and `catalog_dataset_list`, so each page tells the full story for that kind in one place: what's being drafted, and what already exists in inventory, regardless of how far along curation/publication is.

The standalone catalog-section config list page is retired since its content now lives inside these two pages.

## Lifecycle model

The user's mental model, confirmed during brainstorming:

```
Config (Draft → Validated → Submitted)
  → Inventory (CatalogItem created, uncurated/unpublished by default)
    → (Optionally) Publication (added to a Catalog, curated, approved for public)
```

A config's job ends at Submitted — ingestion (`ConfigRecordUpdateView._ingest_catalog_items`) creates the `Entity`/`EntityVersion`/`CatalogItem` immediately, and the config row vanishes from the page the moment that happens. The Inventory section is the single source of truth from that point on; there is no "Submitted" transitional state shown in Configs in Flight.

## Goals

- One page per kind (Models, Datasets) showing the complete lifecycle: in-progress configs on top, inventory below.
- Inventory section shows **all** `CatalogItem`s of that kind that the user has any RBAC visibility into (same binding-based visibility as today's config list), regardless of curation status — not just curated ones. This is a deliberate visibility change from today's `catalog_model_list`/`catalog_dataset_list`, which only show curated (or curated+approved-public for anonymous) items.
- Configs-in-Flight section shows only DRAFT and VALIDATED configs for that kind; both get the same "Edit / Submit →" action (no separate "Submit" vs "Edit" distinction by status).
- Model/dataset names are the primary identifier shown to the user, not the `ConfigRecord.name`, in both sections.
- Inventory rows show, per item: name, type/format, global public-approval status, and a breakdown of curation status per catalog the item belongs to.
- Retire `/catalog/configs/` (the catalog-section `ConfigRecordListView` route) and all nav links to it.

## Non-goals

- No change to the config create/edit/validate/submit flow itself, or to validator logic.
- No change to `myproject_config_record_list` (the non-catalog config list) — out of scope, stays as-is.
- No change to curation/publication workflows (ADR 0020-0023) — this only surfaces their existing status, it doesn't modify how curation happens.
- No kanban/drag-and-drop between stages — this is a read-oriented status view, not a workflow-management UI.

## Anti-goals

- Would fail even if technically working: a page that still requires visiting a separate screen to find out whether a model has been curated or published.
- Would fail: hiding uncurated items from ordinary users again by accident (e.g. reusing `get_visible_catalog_items(..., curated_only=True)` unchanged) — the whole point is that Inventory is binding-scoped, not curation-scoped.

## Page layout

Two stacked sections on `catalog_model_list` (and identically on `catalog_dataset_list`):

### Section 1 — Configs in Flight

- Scope: `ConfigRecord` rows where `is_catalog=True`, `context_kind='catalog_model'` (or `catalog_dataset`), and `status in (DRAFT, VALIDATED)`, visible to the user via the same RBAC binding logic `ConfigRecordListView.get_queryset()` uses today (`UserResourceBinding`/`GroupResourceBinding`, superuser sees all).
- One row **per model/dataset contained in the config**, not one row per `ConfigRecord` — a config can list multiple models. Rows belonging to the same config share a rowspan block: config-level columns (Config name + model count, Status, Family, Created By, Created, Action) span all of that config's model rows; only the "Model Name" column varies per row.
- Columns, left to right: **Model Name** | Config (name + "N models" subtext, links to the config edit/submit page) | Status (Draft/Validated badge) | Family | Created By | Created | Action ("Edit / Submit →", same action regardless of Draft vs Validated).
- The Action column is Contributor+ gated, matching the config module's existing permission model (Viewer is read-only; Contributor+ required server-side for save/validate/submit). A binding-visible Viewer sees the row (name, status, metadata) but no "Edit / Submit →" link — not a disabled control, just absent — since Viewers have no action to take here.
- No pagination: both source lists (`ConfigRecordListView`, `CatalogModelListView`/`CatalogDatasetListView`) render their full result sets today with no pagination, and this design keeps that. Revisit if volume becomes a real problem — note that rowspan-grouped rows don't split cleanly across pages, so adding pagination later will require rethinking the markup approach, not just slicing the queryset.
- Model names are extracted from the config's raw parsed content (`parse_config_content(record.data, record.format)`), reading `display_name or name` from each entry under the `catalog_models` (or `catalog_datasets`) key — the same raw dict access the validator itself uses, before Pydantic validation. This must defensively handle missing/malformed entries (an unsaved draft may have an item with no `name` yet) by falling back to a placeholder or the `ConfigRecord.name` if no models can be extracted at all.
- Extraction runs on every page load for every visible config, so a parse failure on one user's draft must not break the page for other viewers of the same catalog. Wrap extraction per-record in a try/except; on parse failure (unparseable TOML/JSON/YAML, not just a missing field), render that single row with an "Unable to parse" indicator in the Model Name column and fall back to `ConfigRecord.name`, rather than skipping the row or failing the page.
- GSC family configs may use alternate keys (`tools`/`datasets`) before falling back to `catalog_models`/`catalog_datasets` — extraction must check family-specific validator key fallback order, not hardcode the default-family keys.

### Section 2 — Inventory

- Scope: `CatalogItem`s of the relevant kind, filtered to those visible to the user via RBAC binding (not curation status) — this needs a new or adapted query, since `get_visible_catalog_items(curated_only=...)` as it exists today is curation-gated. The binding check itself (Catalog/CatalogGroup/CatalogUngroupedScope/Entity URB/GRB) is reused; only the curation-status gate is removed for this page's purposes.
- One row per `CatalogItem`. Columns: **Model/Dataset Name** (from `entity_version.metadata.display_name|default:name`, links to the item detail page) | Type/Format badge (`metadata.type` for models, `metadata.data_format` for datasets — same fields as today) | Public (global "Approved public" badge if `CatalogItem.approved_public` is true, else a dash — this is a single global flag, not per-catalog) | Catalogs & Curation Status (per-catalog breakdown) | Created.
- The "Catalogs & Curation Status" column lists one chip per `CatalogCurationItem` row for that item (`CatalogCurationItem.objects.filter(item=item).select_related('catalog')`), each chip showing the catalog name (linking to that catalog) and that catalog's curation status badge (Uncurated/In Curation/Curated). An item with zero `CatalogCurationItem` rows (never added to any catalog) shows "Not added to any catalog yet" instead of chips.
- No existing helper aggregates curation rows per item across catalogs — add one (e.g. in `pipes/catalog/utils.py`) rather than querying ad hoc in the view/template.

### Shared page chrome

- Existing filter bar (by type/format), search, grid/list toggle, and "+ New Model/Dataset Config" button (linking to `catalog_config_record_create?kind=catalog_model|catalog_dataset`) stay as they are today, operating on the Inventory section.

## Visibility change (explicit)

Today, non-admin users only see curated items on `catalog_model_list`/`catalog_dataset_list`; anonymous users additionally require `approved_public`. This design changes that: any user with an RBAC binding reaching the item (via its catalogs, groups, or entity) sees it in Inventory **regardless of curation status**. Curation/publication status becomes visible metadata on the row rather than a visibility gate. Anonymous/public-facing views are unaffected in spirit — public visibility rules (ADR 0025) are a separate, narrower concern and should continue to gate what anonymous users see; this change applies to authenticated, bound users.

## What's left to the builder

- Exact query for Inventory's binding-based (non-curation-gated) visibility — likely a variant of `get_visible_catalog_items` with the curation gate removed, or a new function; the builder should decide based on how much logic is actually shared.
- Exact query/filter for Configs-in-Flight (`ConfigRecord.objects.filter(is_catalog=True, context_kind=..., status__in=[DRAFT, VALIDATED])` scoped by the existing binding logic in `ConfigRecordListView.get_queryset`) — whether this becomes a shared helper or is written inline per view.
- Model-name extraction helper: signature, exact fallback behavior for malformed/incomplete drafts, and whether it lives in `pipes/config/` (near `parser.py`) or `pipes/family/` (near validator key logic, since family-specific key fallback order matters).
- New `CatalogCurationItem` aggregation helper's exact location/signature in `pipes/catalog/utils.py`.
- Template/view split: whether `CatalogModelListView`/`CatalogDatasetListView` gain new context variables for the two sections, or whether this becomes two included partials shared by both templates (recommended, given models/datasets mirror each other exactly per the user's explicit confirmation).
- Rowspan table markup approach (manual rowspan calculation in the view vs. a template tag) — the mockup used manual rowspan; the builder should pick whatever's cleanest in Django templates.
- Nav cleanup: remove/redirect the five references found — `pipes/catalog/templates/catalog-left-sidebar.html:38`, `pipes/config/templates/config-record-update.html:14,224`, `pipes/config/templates/config-record-create.html:14`, `pipes/config/views/ConfigRecordDeleteView.py:19` (catalog-section branch only — `myproject_config_record_list` references stay). Builder decides whether `catalog_config_record_list`/`ConfigRecordListView`'s catalog-section URL and view are deleted outright or left dead-code-free via a redirect; deletion is preferred since the brief says "retire."
- ADR: this is an architecturally significant UI/data-flow change (new visibility rule, merged page responsibility) — write a new ADR per CLAUDE.md §4 before implementation, documenting the Inventory visibility change and the Configs-in-Flight/Inventory split, and update the ADR table and CLAUDE.md module docs for `catalog`.
- While touching those docs: `docs/claude/04-adrs-table.md` (ADR 0020 entry) and `docs/claude/02-project-structures.md` still describe `approved_public` as living on `CatalogCurationItem`; it was moved to `CatalogItem` in commit `e308c78` (migration `0009_move_approved_public_to_catalog_item.py`). Correct this as part of this work's documentation-maintenance pass — it's independent of this design but was found stale during review.
- `Inventory` visibility reuses `get_visible_catalog_items(user, kind, curated_only=False, ...)`, which already supports binding-only visibility with no curation gate — confirmed during review, no new visibility primitive needed, just a new call site.
- Two items to verify empirically before/while building, rather than design decisions:
  - **Ingestion-failure gap:** if `_ingest_catalog_items` fails partway through submit, confirm whether a config can end up in a state where it's left DRAFT/VALIDATED (so it vanishes from Configs-in-Flight) with no corresponding `CatalogItem` yet existing (so it's also absent from Inventory) — i.e. silently invisible on this page. If that gap exists today, decide whether this design needs to surface it (e.g. a failed/orphaned state) or whether it's accepted as already out of scope.
  - **`context_kind` reliability:** `ConfigRecord.context_kind` has no DB-level `choices` constraint, and `effective_context_kind`'s anchor-fallback mapping doesn't cover `catalog_model`/`catalog_dataset`. Verify that all catalog-destined `ConfigRecord`s in practice have `context_kind` reliably set to the literal `'catalog_model'`/`'catalog_dataset'` strings — if any don't, they'll silently never appear in Configs-in-Flight rather than erroring visibly.
