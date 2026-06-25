# ADR 0012 — Catalog Design

**Date:** 2026-06-23
**Updated:** 2026-06-25
**Status:** Accepted

---

## Context

PIPES needs a catalog — a persistent, access-controlled registry of published models and
datasets that exist independently of any specific project. Catalog items are standalone:
no project hierarchy, no parent context, no relationships between items. Users can publish
catalog items from a config file and browse/discover them from the `/catalog/` landing page.

Access management for flat catalog items is solved via `Catalog` containers — named,
access-controlled groupings that items belong to. Visibility is determined at the `Catalog`
level, not the item level. Items in no catalog are unlisted.

---

## Decision

### 1. Models

#### `CatalogItem`

`CatalogItem` (in `pipes/catalog/models.py`) is a versioned, immutable snapshot linking a
specific `EntityVersion` to the catalog at publication time.

```python
class CatalogItem(models.Model):
    entity         = ForeignKey('domain.Entity', on_delete=CASCADE)
    entity_version = ForeignKey('domain.EntityVersion', on_delete=PROTECT)
    note       = TextField(blank=True)
    created_at = DateTimeField(auto_now_add=True)
    created_by = ForeignKey(User, null=True, on_delete=SET_NULL)

    class Meta:
        ordering = ['-created_at']
```

No `is_public` or `catalog_version` fields. Visibility is determined entirely by the `Catalog`(s)
the item belongs to. Re-publishing an entity with updated metadata creates a new `EntityVersion`
and a new `CatalogItem` pointing to it — versioning is handled by `EntityVersion`, not here.

Items in no `Catalog` are unlisted: accessible only to their publisher (via `UserResourceBinding`)
and superusers.

#### `Catalog`

`Catalog` is the access-controlled container. It carries `is_public` and is the target of
`GroupResourceBinding` and `UserResourceBinding`.

```python
class Catalog(models.Model):
    name        = CharField(max_length=256)
    description = TextField(blank=True)
    is_public   = BooleanField(default=False)
    items       = ManyToManyField(CatalogItem, blank=True, related_name='catalogs')
    created_by  = ForeignKey(User, null=True, on_delete=SET_NULL)
    created_at  = DateTimeField(auto_now_add=True)
```

`is_public=True` — all items in this catalog are visible to everyone including anonymous users.
`is_public=False` — access controlled via `GroupResourceBinding` / `UserResourceBinding` on
this `Catalog` object.

On creation, the creating user receives an `Admin` `UserResourceBinding` on the `Catalog`.

#### `CatalogGroup`

`CatalogGroup` is a display/organization grouping within a `Catalog`. It has no access role —
access is determined entirely by the parent `Catalog`. It exists solely to support grouped
display on the catalog landing page.

```python
class CatalogGroup(models.Model):
    catalog     = ForeignKey(Catalog, on_delete=CASCADE, related_name='groups')
    name        = CharField(max_length=256)
    description = TextField(blank=True)
    order       = PositiveIntegerField(default=0)
    items       = ManyToManyField(CatalogItem, blank=True, related_name='catalog_groups')
```

A `CatalogGroup` is scoped to exactly one `Catalog`. A `CatalogItem` can belong to multiple
`CatalogGroup`s within the same catalog (M2M). If an item is in a `CatalogGroup`, it must also
be in the parent `Catalog.items` — enforced at the application layer.

Items in `Catalog.items` but in no `CatalogGroup` are displayed as ungrouped.

---

### 2. Catalog Entity Kinds

Two kinds registered in `registry.json` for all families:

| `kind` | label | label_plural |
|--------|-------|-------------|
| `catalog_model` | Model | Models |
| `catalog_dataset` | Dataset | Datasets |

These use the same `Entity` / `EntityVersion` infrastructure as all other kinds. No
`EntityRelationship` rows are created for catalog items.

---

### 3. Schemas

Catalog schemas live in `pipes/family/contrib/default/schemas/`:

- `catalog_model.py` → `CatalogModelSchema`: `catalog_schema`, `schema_version`, `name`,
  `display_name`, `type`, `description`, `requirements`, `other`
- `catalog_dataset.py` → `CatalogDatasetSchema`: `name`, `display_name`, `description`,
  `version`, `data_format`, `location`, `weather_years`, `model_years`, `units`,
  `scenarios`, `sensitivities`, `temporal_info`, `spatial_info`, `source_code`,
  `relevant_links`, `resource_url`, `schema_info`, `other`

Both use `extra="allow"` via `ConfigDict(protected_namespaces=())`.

---

### 4. Validators

Two thin sub-validators, each a `BaseValidator` subclass:

- `CatalogModelValidator` — `SCHEMA_CLASS = CatalogModelSchema`
- `CatalogDatasetValidator` — `SCHEMA_CLASS = CatalogDatasetSchema`

`DefaultValidator` dispatches to these when `kind='catalog_model'` or `kind='catalog_dataset'`.
No context required — catalog validation is purely per-item Pydantic validation. Config data
keys are `catalog_models` (array) and `catalog_datasets` (array). At least one item required;
validation is fail-fast per item.

---

### 5. Config Intake

Catalog items are created via the existing config intake flow (see ADR 0005):

**Web path (`ConfigRecordUpdateView`):**
- `context_kind='catalog_model'` or `context_kind='catalog_dataset'` set at create time
- No anchor entity — `_resolve_intake_context` returns `(None, kind)` for catalog kinds
- The config context panel shows "Config for Model Catalog" / "Config for Dataset Catalog"
- The submit button label changes to "Submit to Catalog"
- Optional `catalog` param (Catalog pk) — if provided and user has Editor+ on that Catalog,
  created items are added to `Catalog.items` immediately; otherwise items are unlisted
- On submit, `_ingest_catalog_items()` creates entities and catalog items, marks the record
  `SUBMITTED`, and redirects to `/catalog/`

**REST API path (`ConfigSubmitAPI` at `POST /api/config/submit/`):**
- Accepts `kind` param (`catalog_model` or `catalog_dataset`), `family` param, optional
  `catalog` param (Catalog pk)
- Returns `{"config_id": ..., "catalog_items": [...pks], "message": "..."}` with `201`

**Shared helper `_ingest_catalog_items(validator, record, kind, family, user, catalog=None)`:**
- Lives in `pipes/config/views/ConfigRecordUpdateView.py`, imported by `ConfigSubmitAPI`
- Per validated item: creates `Entity`, `EntityVersion` (v1), `CatalogItem`,
  `UserResourceBinding` (Admin) for submitting user on the entity
- If `catalog` provided and user has Editor+ on it: adds items to `Catalog.items`
- Adds all created entities to `ConfigRecord.entities` M2M

---

### 6. Access Control

`Catalog` is the RBAC target, using the same `GroupResourceBinding` / `UserResourceBinding`
pattern as projects:

| Binding | Meaning |
|---------|---------|
| `UserResourceBinding(user, Catalog, role=Admin)` | Auto-created on catalog creation |
| `GroupResourceBinding(group, Catalog)` | Grants group members access to all items in the catalog; role from `GroupMembership.role` |

Adding items to a catalog or catalog group requires **Editor (level 3) or Admin (level 4)**
on that catalog.

---

### 7. Visibility (`get_visible_catalog_items`)

A `CatalogItem` is visible to a user if any of the following:

1. It belongs to a `Catalog` with `is_public=True`
2. The user has a `UserResourceBinding` on any `Catalog` containing it
3. The user has a `GroupResourceBinding` (via membership) on any `Catalog` containing it
4. The user has a direct `UserResourceBinding` on the underlying `Entity` (publisher auto-binding)
5. The user is a superuser

Items belonging to no `Catalog` are unlisted (only conditions 4 and 5 apply).

---

### 8. Catalog Landing Page (`/catalog/`)

`CatalogView` (anonymous access allowed for public catalogs):

**Context passed to template:**

| Key | Value |
|-----|-------|
| `recent_catalog_models` | 5 most recent visible `CatalogItem` with `entity__kind='catalog_model'` |
| `recent_catalog_datasets` | Same for `entity__kind='catalog_dataset'` |
| `total_models` | Count of visible model items |
| `total_datasets` | Count of visible dataset items |
| `total_entries` | Sum of above |

---

### 9. Catalog Detail Page

A `Catalog` detail page (`/catalog/<pk>/`) renders items organized by `CatalogGroup`:

```
[Catalog: NREL Energy Models]

Group: Capacity Expansion Models    (order=1)
  - ReEDS
  - TEMOA

Group: Production Cost Models       (order=2)
  - PLEXOS

Ungrouped
  - Some Dataset
```

Items in `Catalog.items` but in no `CatalogGroup` appear in an "Ungrouped" section.

---

### 10. Catalog Container List View (`/catalog/catalogs/`)

`CatalogListView` — authenticated-only (`LoginRequiredMixin`). Template: `catalog-list.html`.

- Visibility: `get_visible_catalogs(user)` — public catalogs + `UserResourceBinding`/`GroupResourceBinding` on `Catalog` + superuser sees all
- Each catalog annotated with `total_items` (Count distinct) and `total_groups` (Count distinct) via queryset `annotate()`
- List/grid toggle via `?view=` param; default `'list'`
- List view: `k-table` with Name, Description, Visibility, Items, Groups, Created by, Created columns
- Grid view: `.catalog-card-grid` with `fa-layer-group` avatar, name, description, visibility badge, footer stats
- `+Catalog` button: placeholder `href="#"` (create view not yet implemented)

### 11. Model and Dataset List Views

`CatalogModelListView` at `/catalog/models/` — "Model Catalog" heading, list/grid toggle (default list), `?type=` server-side filter, `fa-cube` icon. List view columns: Name, Type badge, Description, Created. Grid view: sharp-corner cards.

`CatalogDatasetListView` at `/catalog/datasets/` — "Dataset Catalog" heading, list/grid toggle (default list), `?format=` filter by `data_format`, green `fa-database` avatar. List view columns: Name, Format badge, Description, Version, Created.

Both views use `get_visible_catalog_items(user, kind)` from `pipes/catalog/utils.py`. View mode preserved across filter, clear-filter, and empty-state navigation links.

---

### 11. Detail Views

`CatalogModelDetailView` at `/catalog/models/<pk>/` — page header with avatar + `[kind] title`
+ visibility badge (derived from any containing `Catalog`) + Admin-only Actions dropdown.
Left col: `k-detail-table` with Details/Requirements/Other. Right col: Sources/Collaborators/
Record Info. Breadcrumb: Catalog / Models / Model[pk].

`CatalogDatasetDetailView` at `/catalog/datasets/<pk>/` — same layout. Breadcrumb: Catalog /
Datasets / Dataset[pk].

---

### 13. Left Sidebar

`catalog-left-sidebar.html` sections:
- **My Catalog** — Catalogs (→ `catalog_list`); divider; Models (→ `catalog_model_list`)<sup>items</sup>; Datasets (→ `catalog_dataset_list`)<sup>items</sup>
- **My Sources** — Configs (→ `catalog_config_record_list`)
- **Settings** — Access Groups, Access Roles

---

## URL Structure

```
GET  /catalog/                         → CatalogView (landing page)
GET  /catalog/catalogs/                → CatalogListView (list/grid toggle, default list)
GET  /catalog/models/                  → CatalogModelListView (?type= filter, list/grid toggle, default list)
GET  /catalog/models/<pk>/             → CatalogModelDetailView
GET  /catalog/datasets/                → CatalogDatasetListView (?format= filter, list/grid toggle, default list)
GET  /catalog/datasets/<pk>/           → CatalogDatasetDetailView
GET  /catalog/configs/                 → Catalog ConfigRecord listing
GET  /catalog/configs/create/          → Catalog config create (?kind=catalog_model|catalog_dataset)
GET  /catalog/configs/<id>/            → Catalog config update/submit
```

---

## Consequences

- `CatalogEntry` renamed to `CatalogItem` (table rename migration)
- `is_public` and `catalog_version` removed from `CatalogItem`; `is_public` added to `Catalog`
- New `Catalog` model: `name`, `description`, `is_public`, `items` M2M → `CatalogItem`, `created_by`, `created_at`
- New `CatalogGroup` model: `catalog` FK, `name`, `description`, `order`, `items` M2M → `CatalogItem`; scoped to one catalog; item can appear in multiple groups within same catalog
- `GroupResourceBinding` and `UserResourceBinding` target `Catalog`, not individual `CatalogItem` entities
- Adding items to a catalog requires Editor+ on the `Catalog`
- `_ingest_catalog_entries()` renamed to `_ingest_catalog_items()`; gains optional `catalog` param
- `get_visible_catalog_entries()` renamed to `get_visible_catalog_items()`; visibility query joins through `Catalog`
- Items in no `Catalog` are unlisted — visible only to publisher and superusers
- `CatalogGroup` is display-only; no access role; enforced at application layer that group items are a subset of catalog items
- `catalog_model` and `catalog_dataset` kinds registered in `registry.json` for both `default` and `ifac` families; run `sync_families` at deploy time
- `ConfigSubmitAPI` accepts optional `catalog` param; backward compatible (default: no catalog)
- All catalog templates use `kind_labels.catalog_model` / `kind_labels.catalog_dataset` for family-aware labels
- `catalog.css` independent stylesheet; includes `.k-detail-table` rules
