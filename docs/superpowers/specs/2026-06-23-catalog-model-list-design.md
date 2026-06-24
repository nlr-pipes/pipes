# Catalog Model List Page Design

**Date:** 2026-06-23
**Status:** Approved

---

## Overview

Add `CatalogModelListView` at `/catalog/models/` — a landscape-style card grid (inspired by landscape.lfenergy.org) showing all visible catalog model entries. Type-based filter in the left column. Clicking a card navigates to a detail page.

---

## URL & Navigation

- **URL:** `/catalog/models/`
- **View name:** `catalog_model_list`
- **Breadcrumb:** `Catalog > Models`
- **Left sidebar:** `catalog-left-sidebar.html` — "Models" nav link wired to `catalog_model_list` (currently stub `#`)

---

## Page Structure

Two-column layout within main content (no right sidebar):

| Column | Width | Content |
|--------|-------|---------|
| Filter sidebar | ~220px, fixed left | "Filter by Type" — "All" link + one link per unique type |
| Card grid | flex-grow | `auto-fill` CSS grid of model cards |

Active type filter link highlighted. "All" clears the filter. Empty state: centered muted icon + "No catalog models published yet".

---

## View & Data Layer

**File:** `pipes/catalog/views/CatalogModelListView.py`

**Shared utility:** Extract `_visible_entries(user, kind)` from `CatalogView` into `pipes/catalog/utils.py`. Both `CatalogView` and `CatalogModelListView` import from there.

**GET param:** `?type=<value>` — filters cards by `entity_version__metadata__type` value. Absent or empty = show all.

**Context:**

| Key | Value |
|-----|-------|
| `entries` | Visible `CatalogEntry` queryset, filtered by type if param set, `select_related('entity_version')`, ordered alphabetically by name |
| `all_types` | Sorted list of unique `type` values across all visible entries (unfiltered) |
| `active_type` | Current `?type=` value or `None` |
| `total_count` | Count of all visible entries before type filter |
| `filtered_count` | Count after type filter |

Visibility: same public/RBAC logic as `CatalogView` (anonymous = public only, authenticated = public + RBAC-bound private, superuser = all).

---

## Card Layout

Each card is an `<a>` tag linking to `catalog_model_detail` (detail page, to be implemented separately).

```
┌──────────────────────────┐
│  [blue icon 48px]        │
│  Display Name / name     │
│  [Type badge pill]       │
│                          │
│  Description line 1...   │
│  Description line 2...   │
└──────────────────────────┘
```

- **Avatar:** `.catalog-entry-avatar.avatar-model` (blue `#0079C2`, `fa-cubes` icon) — reuses existing class
- **Name:** `display_name` if set, else `name`
- **Type badge:** small pill, color cycled from project palette by type string hash (blue/green/orange/dark-gray)
- **Description:** 2-line clamp (`-webkit-line-clamp: 2`)
- **Card hover:** subtle lift (`transform: translateY(-2px)`, `box-shadow` deepens)
- **Border radius:** `6px` (matches hero)

---

## CSS

All new styles added to `pipes/catalog/static/css/catalog.css`:

- `.catalog-card-grid` — `display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 1.25rem`
- `.catalog-model-card` — card container: white background, `border-radius: 6px`, `box-shadow`, `padding: 1.25rem`, `text-decoration: none`, `color: inherit`
- `.catalog-model-card:hover` — `transform: translateY(-2px)`, deeper shadow
- `.catalog-type-badge` — small pill, base style; modifier classes `.badge-blue`, `.badge-green`, `.badge-orange`, `.badge-gray` for type colors
- `.catalog-filter-sidebar` — left column styles: fixed width, type link list
- `.catalog-filter-link` — type filter link; `.catalog-filter-link.active` highlighted in blue

---

## Files Changed

| File | Change |
|------|--------|
| `pipes/catalog/utils.py` | New — `get_visible_entries(user, kind)` extracted from `CatalogView` |
| `pipes/catalog/views/CatalogView.py` | Import `get_visible_entries` from utils, remove duplicate logic |
| `pipes/catalog/views/CatalogModelListView.py` | New view |
| `pipes/catalog/views/__init__.py` | Export `CatalogModelListView` |
| `pipes/catalog/urls.py` | Add `catalog/models/` route |
| `pipes/catalog/templates/catalog-model-list.html` | New template |
| `pipes/catalog/templates/catalog-left-sidebar.html` | Wire "Models" link to `catalog_model_list` |
| `pipes/catalog/static/css/catalog.css` | Add grid + card + filter styles |
| `pipes/catalog/tests/test_catalog_model_list_view.py` | New tests |

---

## Detail Page

`CatalogModelDetailView` at `/catalog/models/<pk>/` is **out of scope** for this spec — cards link to it but the view is a stub redirect to the list for now. A separate spec will cover the detail page.
