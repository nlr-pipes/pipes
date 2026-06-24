# ADR 0012 — Catalog Design

**Date:** 2026-06-23
**Updated:** 2026-06-24
**Status:** Accepted

---

## Context

PIPES needs a catalog — a persistent, access-controlled registry of published models and
datasets that exist independently of any specific project. Catalog entries are standalone:
no project hierarchy, no parent context, no relationships between entries. Users can publish
catalog entries from a config file, and browse/discover them from the `/catalog/` landing page.

---

## Decision

### 1. `CatalogEntry` Model

`CatalogEntry` (in `pipes/catalog/models.py`) is a versioned, immutable snapshot linking a
specific `EntityVersion` to the catalog at publication time.

```python
class CatalogEntry(models.Model):
    entity          = ForeignKey('domain.Entity', on_delete=CASCADE)
    entity_version  = ForeignKey('domain.EntityVersion', on_delete=PROTECT)
    catalog_version = PositiveIntegerField()
    published_at    = DateTimeField(auto_now_add=True)
    published_by    = ForeignKey(User, null=True, on_delete=SET_NULL)
    note            = TextField(blank=True)
    is_public       = BooleanField(default=False)

    class Meta:
        unique_together = [('entity', 'catalog_version')]
        ordering = ['entity', '-catalog_version']
```

`is_public=True` — entry is visible to all users including anonymous.
`is_public=False` — entry is access-controlled via RBAC (same `UserResourceBinding` /
`GroupResourceBinding` pattern as projects). On publication, the submitting user receives
an `Admin` `UserResourceBinding` on the underlying `Entity`.

### 2. Catalog Entity Kinds

Two new kinds are added to all families in `registry.json`:

| `kind` | label | label_plural |
|--------|-------|-------------|
| `catalog_model` | Model | Models |
| `catalog_dataset` | Dataset | Datasets |

These kinds are registered via `sync_families`. They use the same `Entity` / `EntityVersion`
infrastructure as all other kinds — `EntityVersion.metadata` stores the validated schema
fields. No relationships (`EntityRelationship`) are created for catalog entities.

### 3. Schemas

Catalog schemas live in `pipes/family/contrib/default/schemas/`:

- `catalog_model.py` → `CatalogModelSchema`: `catalog_schema`, `schema_version`, `name`,
  `display_name`, `type`, `description`, `requirements`, `other`
- `catalog_dataset.py` → `CatalogDatasetSchema`: `name`, `display_name`, `description`,
  `version`, `data_format`, `location`, `weather_years`, `model_years`, `units`,
  `scenarios`, `sensitivities`, `temporal_info`, `spatial_info`, `source_code`,
  `relevant_links`, `resource_url`, `schema_info`, `other`

Both schemas use `extra="allow"` via `ConfigDict(protected_namespaces=())`. These are
intentionally simpler than their project-context counterparts (`ModelSchemaV1`,
`DatasetSchemaV1`) — no scheduling fields, no ancestry constraints.

### 4. Validators

Two thin sub-validators, each a `BaseValidator` subclass:

- `CatalogModelValidator` — `SCHEMA_CLASS = CatalogModelSchema`
- `CatalogDatasetValidator` — `SCHEMA_CLASS = CatalogDatasetSchema`

`DefaultValidator` dispatches to these when `kind='catalog_model'` or `kind='catalog_dataset'`.
No context is required — catalog validation is purely per-item Pydantic validation. The config
data keys are `catalog_models` (array) and `catalog_datasets` (array). At least one item is
required; validation is fail-fast per item.

### 5. Config Intake

Catalog entries are submitted via the existing config intake flow (see ADR 0005):

**Web path (`ConfigRecordUpdateView`):**
- `context_kind='catalog_model'` or `context_kind='catalog_dataset'` is set at create time
  when the user arrives from `/catalog/` via `?kind=catalog_model` or `?kind=catalog_dataset`
- No anchor entity — `_resolve_intake_context` returns `(None, kind)` for catalog kinds
- The config context panel shows "Config for Model Catalog" / "Config for Dataset Catalog"
  with a standalone message (no ancestry tree)
- The submit button label changes to "Submit to Catalog"
- On submit, `_ingest_catalog_entries()` creates entities and catalog entries, marks the
  record `SUBMITTED`, and redirects to `/catalog/`

**REST API path (`ConfigSubmitAPI` at `POST /api/config/submit/`):**
- Accepts `kind` param (`catalog_model` or `catalog_dataset`) and `family` param
- Returns `{"config_id": ..., "catalog_entries": [...pks], "message": "..."}` with `201`

**Shared helper `_ingest_catalog_entries(validator, record, kind, family, user)`:**
- Lives in `pipes/config/views/ConfigRecordUpdateView.py`
- Imported by `ConfigSubmitAPI`
- Per validated item: creates `Entity`, `EntityVersion` (v1, `schema_version='v1'`), `CatalogEntry` (`catalog_version=1`, `is_public=False`), `UserResourceBinding` (Admin) for submitting user
- Adds all created entities to `ConfigRecord.entities` M2M

### 6. Catalog Landing Page (`/catalog/`)

`CatalogView` (no `LoginRequiredMixin` — anonymous access allowed):

**Visibility logic (`get_visible_catalog_entries(user, kind)` in `pipes/catalog/utils.py`):**

| User type | Visible entries |
|-----------|----------------|
| Anonymous | `is_public=True` only |
| Authenticated non-superuser | `is_public=True` + private entries via `UserResourceBinding` or `GroupResourceBinding` |
| Superuser | All entries of the kind |

`distinct()` is applied to prevent duplicates when both binding types match.

**Context passed to template:**

| Key | Value |
|-----|-------|
| `recent_catalog_models` | 5 most recent visible `CatalogEntry` with `entity__kind='catalog_model'`, `select_related('entity_version')`, ordered by `-published_at` |
| `recent_catalog_datasets` | Same for `entity__kind='catalog_dataset'` |
| `total_models` | Count of visible model entries |
| `total_datasets` | Count of visible dataset entries |
| `total_entries` | Sum of above |

### 7. Template and Styles

- `pipes/catalog/templates/catalog.html` — hero (subtitle: "A shared registry of published models and datasets available across projects and teams.") + stat cards + two-panel recent entries (entries linked to detail pages) + "Add Catalog Entry" section
- `pipes/catalog/static/css/catalog.css` — independent CSS file; includes `.k-detail-table` rules (shared with `myspace.css`)
- Hero stat icons use `.catalog-stat-icon.icon-models` / `.icon-datasets` / `.icon-total` (not Bootstrap `.bg-*` classes, which use `!important` and would override the background colors)
- "Add Catalog Entry" section links to `catalog_config_record_create?kind=catalog_model` and `catalog_config_record_create?kind=catalog_dataset`; labels use `kind_labels` so IFAC renders "Tool Catalog" / "Dataset Catalog"

### 8. Catalog Model List (`/catalog/models/`)

`CatalogModelListView` — landscape-style card grid (inspired by landscape.lfenergy.org):

**Shared utility:** `get_visible_catalog_entries(user, kind)` in `pipes/catalog/utils.py` — used by all catalog views. Handles anonymous/authenticated/superuser visibility via `UserResourceBinding` + `GroupResourceBinding`.

**Filter:** `?type=` GET param filters by `entity_version.metadata['type']` value. No JS — server-side filter link reload. Absent/empty = show all.

**Context keys:** `entries` (list, alphabetically sorted by name, filtered by type), `all_types` (sorted unique types from all visible entries), `active_type` (str or None), `total_count` (unfiltered), `filtered_count` (after type filter). Queryset is materialized once with `list()` upfront — all derivations run in-memory.

**Card layout:** Each card is an `<a>` to `catalog_model_detail`. Contains:
- Avatar: blue square (`#0079C2`), `fa-cube` icon (single cube — represents a single model)
- Name: `display_name` if set, else `name`
- Type badge: color-coded pill (capacity→blue, demand/load→green, production/cost→orange, else→gray)
- Description: 2-line clamp (`-webkit-line-clamp: 2`)
- Public badge if `is_public=True`

**Card style:** No border-radius — sharp corners. Hover lifts card (`translateY(-2px)`, deeper shadow).

**`CatalogModelDetailView`** at `/catalog/models/<pk>/` — full two-column detail page (`LoginRequiredMixin`). Page header: avatar + `[kind] title` + visibility badge inline + Admin-only Actions dropdown (delete). Left col: `k-detail-table` with Details/Requirements/Other sections. Right col: Sources card, Collaborators card, Record Info card (published by/at, catalog version). Breadcrumb: Catalog / Models / Model[pk]. Admin-only delete via Actions dropdown triggers confirmation modal posting to `catalog_model_delete`.

**`CatalogModelDeleteView`** at `/catalog/models/<pk>/delete/` — POST only, Admin (level 4) required, `transaction.atomic()` two-step delete (`entry.delete()` then `entity.delete()`) to release the `PROTECT` FK on `EntityVersion`, redirects to `catalog_model_list`.

### 9. Left Sidebar

`catalog-left-sidebar.html` has three sections:
- **My Catalog** — Models link (wired to `catalog_model_list`, active on `catalog_model_list` + `catalog_model_detail`); Datasets link (wired to `catalog_dataset_list`, active on `catalog_dataset_list` + `catalog_dataset_detail`)
- **My Sources** — Configs (links to `catalog_config_record_list`)
- **Settings** — Access Groups, Access Roles

### 10. Example Data

`example-data/catalog-models/` and `example-data/catalog-datasets/` contain four example
config files demonstrating single and multiple entry submissions in TOML and YAML formats.

### 10a. Catalog Dataset List (`/catalog/datasets/`)

`CatalogDatasetListView` — direct mirror of `CatalogModelListView` for `catalog_dataset` kind:

- **Filter:** `?format=` GET param filters by `entity_version.metadata['data_format']`; filter bar label "Filter by Format"
- **Context keys:** `entries`, `all_formats`, `active_format`, `total_count`, `filtered_count`
- **Card:** green avatar (`#7DA544`), `fa-database` icon, `display_name` or `name`, format badge, description (2-line clamp), version (`v<version>`), public badge
- **Format badge colors:** parquet/hdf5 → blue, csv/tsv → green, netcdf/zarr → orange, else → gray
- **CSS:** adds `.catalog-dataset-card` alongside `.catalog-model-card` for future dataset-specific overrides; avatar color managed via CSS (not inline style)

`CatalogDatasetDetailView` at `/catalog/datasets/<pk>/` — full two-column detail page (`LoginRequiredMixin`). Same layout as model detail: page header with avatar + `[kind] title` + visibility badge + Admin-only Actions dropdown. Left col: `k-detail-table` with Details/Coverage/Location/Temporal-Spatial/Source Code/Schema Info/Other sections (all conditional). Right col: Sources, Collaborators, Record Info. Breadcrumb: Catalog / Datasets / Dataset[pk].

`CatalogDatasetDeleteView` at `/catalog/datasets/<pk>/delete/` — POST only, Admin (level 4), same two-step atomic delete pattern as model delete, redirects to `catalog_dataset_list`.

---

## URL Structure

```
GET  /catalog/                         → CatalogView (landing page)
GET  /catalog/models/                  → CatalogModelListView (?type= filter)
GET  /catalog/models/<pk>/             → CatalogModelDetailView (two-column detail)
GET  /catalog/datasets/                → CatalogDatasetListView (?format= filter)
GET  /catalog/datasets/<pk>/           → CatalogDatasetDetailView (two-column detail)
GET  /catalog/configs/                 → Catalog ConfigRecord listing
GET  /catalog/configs/create/          → Catalog config create (+ ?kind=catalog_model or ?kind=catalog_dataset)
GET  /catalog/configs/<id>/            → Catalog config update/submit
```

---

## Consequences

- `CatalogEntry.is_public` (BooleanField, default `False`) — added in migration `0002`
- `catalog_model` and `catalog_dataset` kinds registered in `registry.json` for both `default` and `ifac` families; run `sync_families` at deploy time
- `_ingest_catalog_entries()` is a module-level helper in `ConfigRecordUpdateView.py`, imported by `ConfigSubmitAPI` — shared ingestion logic avoids duplication
- Catalog entities receive no `EntityRelationship` rows — they are flat
- `ConfigSubmitAPI` now accepts `kind` and `family` params; default `kind='project'` preserves backward compatibility
- `ConfigRecordCreateView._resolve_intake_context` was updated to pass `kind` to the template even when no anchor is present (catalog case)
- The catalog landing page CSS uses `icon-models` / `icon-datasets` / `icon-total` modifier classes instead of Bootstrap `bg-*` to avoid specificity conflicts
- `get_visible_catalog_entries(user, kind)` lives in `pipes/catalog/utils.py` — shared by all catalog views; handles public/RBAC/superuser visibility in one place
- `CatalogModelListView` at `/catalog/models/` with `?type=` server-side filter; context: `entries`, `all_types`, `active_type`, `total_count`, `filtered_count`
- `CatalogModelDetailView` at `/catalog/models/<pk>/` — full detail page; uses `get_visible_catalog_entries` for 404 guard; `CatalogModelDeleteView` (Admin only, two-step atomic delete)
- `CatalogDatasetDetailView` at `/catalog/datasets/<pk>/` — full detail page; uses `get_visible_catalog_entries`; `CatalogDatasetDeleteView` (Admin only, two-step atomic delete)
- Model list cards use `fa-cube` (single cube icon) with no border-radius (sharp corners); hover lifts card
- Sidebar Models link wired to `catalog_model_list`; Datasets link wired to `catalog_dataset_list`
- `CatalogDatasetListView` at `/catalog/datasets/` with `?format=` server-side filter; `CatalogDatasetDetailView` full detail page with `CatalogDatasetDeleteView` (Admin only) — same pattern as model detail
- "View all Datasets" button on catalog landing page wired to `catalog_dataset_list`
- All catalog templates use `kind_labels.catalog_model` and `kind_labels.catalog_dataset` (not hardcoded strings) so labels adapt per family — on IFAC, `catalog_model` renders as "Tool"/"Tools"
