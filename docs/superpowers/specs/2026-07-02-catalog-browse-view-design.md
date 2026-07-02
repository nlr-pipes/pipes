# Catalog Browse View — Design Spec

**Date:** 2026-07-02
**Status:** Approved

---

## Overview

A read-only, full-width web page for browsing items in a single `Catalog`, organized by `CatalogGroup`. No editing controls, no sidebars. Complements `CatalogDetailView` (management) by giving a clean presentation surface for catalog contents.

---

## View

**Name:** `CatalogBrowseView`
**File:** `pipes/catalog/views/CatalogBrowseView.py`
**URL:** `GET /catalogs/<pk>/browse/` → URL name `catalog_browse`

### Access

- `LoginRequiredMixin` — login required.
- Visibility gate: `get_visible_catalogs(request.user)` — same as `CatalogDetailView`. Users who cannot see the catalog get 404.
- No access group / collaborator context needed.

### Context

| Key | Value |
|-----|-------|
| `catalog` | The `Catalog` object |
| `groups_with_items` | List of `{group, items}` dicts, ordered by `CatalogGroup.order, name` |
| `ungrouped_items` | `CatalogItem` queryset — items in `catalog.items` but in no group |
| `is_admin` | `True` if user is superuser or has Admin (level 4) on catalog |
| `view_mode` | `'list'` (default) or `'grid'` from `?view=` query param |
| `left_sidebar_hidden` | `True` |
| `right_sidebar_hidden` | `True` |

---

## Template

**File:** `pipes/catalog/templates/catalog-browse.html`
**Extends:** `base.html`

### Sidebars

Both hidden via context — no `{% block left_sidebar %}` or `{% block right_sidebar %}` content. Full-width layout.

### Sub-nav breadcrumb

```
Catalogs → [catalog.name] → Browse
```

`Catalogs` → `catalog_list`, `[catalog.name]` → `catalog_detail` (for admins only, otherwise plain text).

### Page header

- Left: catalog avatar (`fa-layer-group`) + catalog name + visibility badge (`Public` / `Private`)
- Right:
  - "Manage" button — links to `catalog_detail/<pk>/`, visible to admins only (`is_admin`)
  - List/grid toggle (`btn-group`, same pattern as `CatalogModelListView`)

### Content sections

Groups rendered in `order, name` order. Each group:
- Section heading: group name (`fw-semibold`, left-rail `border-left: 3px solid #0079C2`)
- Items in list or grid layout (see below)

Ungrouped items rendered last under the heading **"Other Items"**, only if any exist.

Empty state: if catalog has no items at all, show a muted message "This catalog has no items yet."

### List view (default)

`<table class="table table-sm">` per section:

| Column | Content |
|--------|---------|
| Name | Linked to `catalog_model_detail` or `catalog_dataset_detail` |
| Kind | Badge (`Model` / `Dataset`) |
| Description | Truncated to 120 chars |

### Grid view

`.catalog-card-grid` (same CSS class as `CatalogListView` grid). Per item: `fa-cube` (model) or `fa-database` (dataset) avatar, name (linked), kind badge, description snippet.

---

## Link from Detail Page

A **"Browse"** button added to the `catalog-detail.html` page header, between the catalog name/badge and the Actions dropdown. Visible to all users who can see the catalog (not just admins). Style: `btn btn-sm btn-outline-primary`, icon `fa-eye`.

---

## URL Registration

```python
path('catalogs/<int:pk>/browse/', CatalogBrowseView.as_view(), name='catalog_browse'),
```

Added to `pipes/catalog/urls.py` and imported in `pipes/catalog/views/__init__.py`.

---

## Out of Scope

- Filtering by kind or type (no `?type=` / `?format=` params)
- Anonymous access (login required, consistent with `CatalogDetailView`)
- Pagination (catalog sizes are expected to be small)
- Any editing, access management, or collaborator UI
