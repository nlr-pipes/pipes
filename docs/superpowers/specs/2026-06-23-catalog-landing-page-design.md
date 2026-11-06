# Catalog Landing Page Design

**Date:** 2026-06-23
**Status:** Approved

---

## Overview

Implement the `/catalog/` landing page as a dashboard summary page — a MyProject-style hero + stats + recent activity view for the Catalog section. The page shows published catalog models and datasets at a glance.

---

## Page Structure

**URL:** `/catalog/`
**View:** `pipes/catalog/views/CatalogView.py`
**Template:** `pipes/catalog/templates/catalog.html`
**Left sidebar:** `catalog-left-sidebar.html` (existing, unchanged)

Three-column base layout (same as MyProject). No right sidebar.

Main content top-to-bottom:
1. **Hero banner** — title "Catalog", subtitle "Published models and datasets", three stat cards
2. **Two-panel section** — Recent Catalog Models (left) + Recent Catalog Datasets (right)

---

## Hero Stats

| Stat | Icon | Color | Value |
|------|------|-------|-------|
| Total Models | `fa-cubes` | `bg-primary` (#0079C2) | Count of `CatalogEntry` with `entity__kind='catalog_model'` visible to user |
| Total Datasets | `fa-database` | `bg-success` (#7DA544) | Count of `CatalogEntry` with `entity__kind='catalog_dataset'` visible to user |
| Total Entries | `fa-layer-group` | `bg-warning` (#FFC423) | Sum of the above |

---

## Two-Panel Section

Each panel is a `col-lg-6` Bootstrap card:

**Recent Catalog Models panel:**
- Header: `fa-cubes` icon + "Recent Catalog Models" + "View all" button (stub `href="#"`, `btn-sm btn-outline-primary`)
- Body: list of up to 5 most recently published model `CatalogEntry` rows
- Each row shows: name, type, published date as `timesince`
- Empty state: muted `fa-cubes` icon (4rem) + "No catalog models published yet"

**Recent Catalog Datasets panel:**
- Header: `fa-database` icon + "Recent Catalog Datasets" + "View all" button (stub `href="#"`, `btn-sm btn-outline-primary`)
- Body: list of up to 5 most recently published dataset `CatalogEntry` rows
- Each row shows: name, version, data_format, published date as `timesince`
- Empty state: muted `fa-database` icon (4rem) + "No catalog datasets published yet"

---

## Visibility / Access Control

`CatalogEntry` gets a new `is_public = BooleanField(default=False)` field.

**Public entries** (`is_public=True`): visible to all users including anonymous.
**Private entries** (`is_public=False`): filtered by RBAC — same `UserResourceBinding` + `GroupResourceBinding` pattern as `MyProjectView._accessible_entities()`, scoped to `Entity` objects.

`CatalogView` handles anonymous users gracefully (no `LoginRequiredMixin`). For anonymous users only public entries are shown.

---

## Data Layer

`CatalogView.get_context_data()` passes:
- `recent_catalog_models` — 5 most recent visible model entries (with prefetched `entity_version`)
- `recent_catalog_datasets` — 5 most recent visible dataset entries (with prefetched `entity_version`)
- `total_models` — count of visible model entries
- `total_datasets` — count of visible dataset entries
- `total_entries` — `total_models + total_datasets`

Queries filter on `entity__kind='catalog_model'` and `entity__kind='catalog_dataset'` respectively.

---

## Styling

- New `catalog/static/css/catalog.css` — owns all catalog-specific styles (hero, stat cards, entry list items)
- Does **not** import or depend on `myproject.css`
- Loaded via `{% block extra_styles %}` in `catalog.html`
- Follows project color standards: blue `#0079C2`, green `#7DA544`, yellow `#FFC423`
- Uses `.container-fluid` inside `.main-content` per layout rules

---

## Migration

A new migration is needed to add `is_public` to `CatalogEntry`.

---

## Files Changed

| File | Change |
|------|--------|
| `pipes/catalog/models.py` | Add `is_public = BooleanField(default=False)` |
| `pipes/catalog/migrations/0002_catalogentry_is_public.py` | New migration |
| `pipes/catalog/views/CatalogView.py` | Implement full view logic |
| `pipes/catalog/templates/catalog.html` | Implement full template |
| `pipes/catalog/static/css/catalog.css` | New CSS file |
