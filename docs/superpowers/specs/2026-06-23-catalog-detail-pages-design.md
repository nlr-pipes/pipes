# Catalog Model & Dataset Detail Pages Design

**Date:** 2026-06-23
**Status:** Approved

---

## Overview

Replace the stub `CatalogModelDetailView` and `CatalogDatasetDetailView` (which currently redirect to their respective list pages) with full two-column detail pages. Add delete views for Admin users. Wire card links on both list pages to the real detail pages.

---

## URLs

| View | URL | Name |
|------|-----|------|
| `CatalogModelDetailView` | `/catalog/models/<pk>/` | `catalog_model_detail` |
| `CatalogModelDeleteView` | `/catalog/models/<pk>/delete/` | `catalog_model_delete` |
| `CatalogDatasetDetailView` | `/catalog/datasets/<pk>/` | `catalog_dataset_detail` |
| `CatalogDatasetDeleteView` | `/catalog/datasets/<pk>/delete/` | `catalog_dataset_delete` |

---

## Access Control

- **Detail views:** `LoginRequiredMixin` + `get_visible_catalog_entries(request.user, kind)` for 404 guard — private entries return 404 for unauthorized users
- **Delete views:** `LoginRequiredMixin` + `user_has_role_on_object(request.user, entity, min_level=4)` (Admin only); `POST` only
- On delete: `entity.delete()` — cascades to `EntityVersion` and `CatalogEntry` via FK CASCADE; redirects to `catalog_model_list` / `catalog_dataset_list`

---

## Page Layout

Two-column layout (`col-lg-8` / `col-lg-4`), same pattern as project overview page.

**Breadcrumb:** `Catalog > Models > <name>` / `Catalog > Datasets > <name>`

**Sub-nav:** breadcrumb only — no action buttons in sub-nav

---

## Left Column (`col-lg-8`) — Metadata

### Model Detail

Card with:
- **Header row:** small `fa-cube` icon (blue `#0079C2`, `32×32px`) + display_name/name (h2) + type badge (same color logic as list: capacity→blue, demand/load→green, production/cost→orange, else→gray)
- **Overview section:** full description (no truncation)
- **Details section** (`<dl>`): catalog_schema, schema_version, type
- **Requirements section:** key/value pairs from `requirements` dict — skip section if empty
- **Other section:** key/value pairs from `other` dict — skip section if empty

### Dataset Detail

Card with:
- **Header row:** small `fa-database` icon (green `#7DA544`, `32×32px`) + display_name/name (h2) + data_format badge
- **Overview section:** full description
- **Details section** (`<dl>`): version, previous_version, data_format, resource_url, relevant_links (as list of links)
- **Coverage section** (`<dl>`): weather_years, model_years, units, scenarios, sensitivities — skip section if all empty
- **Location section:** key/value pairs from `location` dict — skip section if empty
- **Temporal / Spatial section:** extent and fidelity from `temporal_info` / `spatial_info` — skip section if both are blank
- **Source Code section:** location (as link if URL), branch, tag from `source_code` — skip section if all blank
- **Schema Info section:** key/value pairs from `schema_info` dict — skip section if empty
- **Other section:** key/value pairs from `other` dict — skip section if empty

---

## Right Column (`col-lg-4`) — Three stacked cards

### Sources Card

- Header: `fa-file-import` icon, "Sources"
- Body: config records linked to this entity via `entity.config_records.filter(context_kind=entity.kind)`, ordered by `-created_at`
- Each row: config name (link to `catalog_config_record_update`), format, status badge (Submitted=blue, Validated=green, Draft=gray)
- Empty state: "—"

### Collaborators Card

- Header: `fa-users` icon, "Collaborators"
- Body: reuses `collaborators_context(request, entity, add_url_name='entity_access_group_add', revoke_url_name='entity_access_group_revoke')` — same table as project overview (email, full name, group, role badge)
- Empty state: "No collaborators yet."

### Record Info Card

- Header: `fa-circle-info` icon, "Record Info"
- Body: Published by (full name or email), Published at (date), Catalog version, Public/Private badge
- **Footer (Admin only):** "Delete" button (`btn-outline-danger btn-sm`) opens a Bootstrap confirmation modal
  - Modal title: "Delete Catalog Model" / "Delete Catalog Dataset"
  - Modal body: "This will permanently delete **<name>** and all associated data. This action cannot be undone."
  - Modal footer: Cancel button + "Delete" button (posts to `catalog_model_delete` / `catalog_dataset_delete`)

---

## View Logic

### `CatalogModelDetailView` / `CatalogDatasetDetailView`

```python
entry = get_object_or_404(
    get_visible_catalog_entries(request.user, kind).select_related('entity', 'entity_version', 'published_by'),
    pk=pk
)
entity = entry.entity
ctx = {
    'entry': entry,
    'entity': entity,
    'meta': entry.entity_version.metadata,
}
ctx.update(collaborators_context(request, entity,
    add_url_name='entity_access_group_add',
    revoke_url_name='entity_access_group_revoke',
))
ctx['source_configs'] = entity.config_records.filter(
    context_kind=entity.kind
).order_by('-created_at')
```

### `CatalogModelDeleteView` / `CatalogDatasetDeleteView`

- `POST` only
- Fetch `entity` from `get_visible_catalog_entries(request.user, kind)` — 404 if not visible
- Check `user_has_role_on_object(request.user, entity, min_level=4)` — 403 if not Admin
- Call `entity.delete()`
- Redirect to list

---

## Files Changed

| File | Change |
|------|--------|
| `pipes/catalog/views/CatalogModelDetailView.py` | Replace stub with full view |
| `pipes/catalog/views/CatalogModelDeleteView.py` | New delete view |
| `pipes/catalog/views/CatalogDatasetDetailView.py` | Replace stub with full view |
| `pipes/catalog/views/CatalogDatasetDeleteView.py` | New delete view |
| `pipes/catalog/views/__init__.py` | Export new delete views |
| `pipes/catalog/urls.py` | Add delete URL routes |
| `pipes/catalog/templates/catalog-model-detail.html` | New template |
| `pipes/catalog/templates/catalog-dataset-detail.html` | New template |
| `pipes/catalog/tests/test_catalog_model_detail_view.py` | New tests |
| `pipes/catalog/tests/test_catalog_dataset_detail_view.py` | New tests |
