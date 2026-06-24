# Catalog Dataset List Page Design

**Date:** 2026-06-23
**Status:** Approved

---

## Overview

Add `CatalogDatasetListView` at `/catalog/datasets/` — a direct mirror of `CatalogModelListView` for catalog datasets. Same landscape-style card grid layout, horizontal filter bar above the grid, server-side `?format=` filter by `data_format`.

---

## URL & Navigation

- **URL:** `/catalog/datasets/`
- **View name:** `catalog_dataset_list`
- **Breadcrumb:** `Catalog > Datasets`
- **Sidebar:** "Datasets" link wired to `catalog_dataset_list`, active on `catalog_dataset_list` + `catalog_dataset_detail`

---

## View & Data Layer

**File:** `pipes/catalog/views/CatalogDatasetListView.py`

Reuses `get_visible_entries(user, 'catalog_dataset')` from `pipes/catalog/utils.py`.

**GET param:** `?format=<value>` — filters by `entity_version.metadata.get('data_format')`. Absent/empty = show all.

**Context:**

| Key | Value |
|-----|-------|
| `entries` | Visible entries filtered by format, alphabetically sorted by name, list upfront |
| `all_formats` | Sorted list of unique non-empty `data_format` values across all visible entries |
| `active_format` | Current `?format=` value or `None` |
| `total_count` | Count of all visible entries before format filter |
| `filtered_count` | Count after format filter |

**Stub detail:** `CatalogDatasetDetailView` at `/catalog/datasets/<pk>/` — same visibility-guarded redirect to `catalog_dataset_list` as the model detail stub.

---

## Card Layout

Each card is an `<a>` to `catalog_dataset_detail`. Contains:

- **Avatar:** green square (`#7DA544`), `fa-database` icon — reuses `.catalog-entry-avatar.avatar-dataset` pattern
- **Name:** `display_name` if set, else `name`
- **Format badge:** same `.catalog-type-badge` style; color: `badge-blue` for parquet/hdf5, `badge-green` for csv/tsv, `badge-orange` for netcdf/zarr, else `badge-gray`
- **Description:** 2-line clamp
- **Version:** small muted text showing `v<version>` below description
- **Public badge** if `is_public=True`

Same card styles as model list — no border-radius, hover lift.

---

## Filter Bar

Horizontal above the grid, same `.catalog-filter-bar` / `.catalog-filter-pill` CSS:

- Label: "FILTER BY FORMAT"
- Pills: "All" + one per unique `data_format` value

---

## Files Changed

| File | Change |
|------|--------|
| `pipes/catalog/views/CatalogDatasetListView.py` | New view |
| `pipes/catalog/views/CatalogDatasetDetailView.py` | New stub detail view |
| `pipes/catalog/views/__init__.py` | Export new views |
| `pipes/catalog/urls.py` | Add `catalog/datasets/` and `catalog/datasets/<int:pk>/` routes |
| `pipes/catalog/templates/catalog-dataset-list.html` | New template |
| `pipes/catalog/templates/catalog-left-sidebar.html` | Wire "Datasets" link |
| `pipes/catalog/tests/test_catalog_dataset_list_view.py` | New tests |
