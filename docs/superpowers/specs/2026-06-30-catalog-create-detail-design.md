# Catalog Create & Detail Views — Design Spec

**Date:** 2026-06-30
**Status:** Approved
**Feature:** CatalogCreateView, CatalogDetailView, CatalogUpdateView

---

## Overview

Add the ability for any authenticated user to create a `Catalog`, then manage its
`CatalogGroup`s and `CatalogItem` assignments from a single detail page. Admin users
on the catalog can edit everything inline and save with one button.

---

## URL Changes

The existing `/catalog/catalogs/` list URL is moved to `/catalogs/`. Three new URLs are added:

```
GET       /catalogs/               → CatalogListView     (catalog_list)       [existing, URL updated]
GET/POST  /catalogs/create/        → CatalogCreateView   (catalog_create)     [new]
GET       /catalogs/<pk>/          → CatalogDetailView   (catalog_detail)     [new]
POST      /catalogs/<pk>/update/   → CatalogUpdateView   (catalog_update)     [new]
```

`/catalog/models/`, `/catalog/datasets/`, and all other catalog URLs are unchanged.

The `+ Catalog` button in `catalog-list.html` (currently `href="#"`) is wired to `catalog_create`.

---

## CatalogCreateView

**File:** `pipes/catalog/views/CatalogCreateView.py`
**Template:** `catalog-create.html`
**Access:** `LoginRequiredMixin` — any authenticated user

### Form fields

| Field | Type | Required |
|-------|------|----------|
| `name` | text input | Yes |
| `description` | textarea | No |
| `is_public` | checkbox | No (default: False/Private) |

### On POST success

1. Create `Catalog` object
2. Create `UserResourceBinding(user, catalog, role=Admin)` for the creator
3. Redirect to `catalog_detail/<pk>/`

### Breadcrumb

`Catalogs / New Catalog`

---

## CatalogDetailView

**File:** `pipes/catalog/views/CatalogDetailView.py`
**Template:** `catalog-detail.html`
**Access:** `LoginRequiredMixin` — visibility via `get_visible_catalogs(user)`

### Layout

Two-column layout matching the existing model/dataset detail pattern.

#### Page header
- Catalog name + visibility badge (`Public` / `Private`)
- Admin-only **Actions** dropdown: Edit (scrolls to form), Delete (modal)

#### Left column (~60%)

**Catalog Info card** (read-only display)
- Name, description, visibility

**Groups & Items card**
- For Admin users: editable form. For others: read-only display.
- Each `CatalogGroup` rendered as a named section:
  - Group name (editable inline for admins)
  - List of items in the group (name + kind badge)
  - **+ Add Items** button → Bootstrap modal with searchable list of visible `CatalogItem`s not yet in this group; multi-select checkboxes
  - Remove item button (×) per item (marks for removal on Save)
  - Remove group checkbox — if checked on Save, group is deleted (items removed from group, stay in catalog)
- **+ Add Group** row at the bottom: text input + Add button; creates a new group entry in the form (not saved until Save)
- **Ungrouped items** section at the bottom: items in `Catalog.items` not in any group
  - **+ Add Items** button (same modal pattern)
  - Remove item button per item
- **Save** button at the bottom commits all changes

#### Right column (~40%)

- **Visibility card** — Public/Private badge; Admin-only `is_public` toggle (inline form POST to `catalog_update`)
- **Access Groups card** — standard `partials/collaborators.html` panel (add/revoke group bindings on the `Catalog` object, via new `catalog_access_group_add` / `catalog_access_group_revoke` URL names)
- **Record Info card** — Created by, Created date

### Breadcrumb

`Catalogs / Catalog[pk]`

### Context keys

| Key | Value |
|-----|-------|
| `catalog` | `Catalog` object |
| `is_admin` | bool — user has Admin (level 4) on this catalog |
| `groups_with_items` | list of `{group, items[]}` dicts, ordered by `group.order` |
| `ungrouped_items` | `CatalogItem` queryset — in `catalog.items` but in no group |
| `all_visible_items` | all `CatalogItem`s visible to the user (for the item picker modal) |
| `collaborator_rows` | from `collaborators_context()` |
| `group_bindings` | from `collaborators_context()` |
| `user_groups` | from `collaborators_context()` |

---

## CatalogUpdateView

**File:** `pipes/catalog/views/CatalogUpdateView.py`
**Access:** `LoginRequiredMixin` + Admin (level 4) on the catalog — returns 403 otherwise

### POST body structure

The form POSTs a flat set of fields that the view parses:

| Field | Meaning |
|-------|---------|
| `name` | Catalog name |
| `description` | Catalog description |
| `is_public` | Checkbox for visibility |
| `group_ids[]` | PKs of existing groups to keep (omitted = deleted if empty, or force-removed) |
| `group_names[]` | Names parallel to `group_ids[]` (allows rename) |
| `new_group_names[]` | Names for newly added groups |
| `group_{id}_items[]` | Item PKs assigned to group with `id` |
| `new_group_{idx}_items[]` | Item PKs for new group at index `idx` |
| `ungrouped_items[]` | Item PKs for the ungrouped section |

### Save logic (single transaction)

1. Update `catalog.name`, `catalog.description`, `catalog.is_public`
2. Delete `CatalogGroup`s whose PKs are absent from `group_ids[]`
3. Rename surviving groups from `group_names[]`
4. Create new `CatalogGroup`s from `new_group_names[]`
5. Reconcile `CatalogGroup.items` M2M for each group
6. Reconcile `Catalog.items` M2M — union of all group items + ungrouped items
7. Redirect to `catalog_detail/<pk>/` with Django messages success flash

---

## Access Control

- **Create:** Any authenticated user. Creator auto-receives `UserResourceBinding(Admin)`.
- **View detail:** Any user who can see the catalog via `get_visible_catalogs()`.
- **Edit (Save POST):** Admin (level 4) on the catalog only.
- **Visibility toggle (right col):** Admin only — same `catalog_update` endpoint.
- **Access group management:** Admin only — uses two new views `CatalogAccessGroupAddView` (`POST /catalogs/<pk>/access/add/`) and `CatalogAccessGroupRevokeView` (`POST /catalogs/<pk>/access/<gid>/revoke/`) that mirror `EntityAccessGroupAddView` / `EntityAccessGroupRevokeView` but target `Catalog` content type. The collaborators partial already accepts `add_url` / `revoke_url_name` generically, so no template changes needed.

---

## Files Changed / Created

| File | Action |
|------|--------|
| `pipes/catalog/urls.py` | Update `catalog_list` path; add 3 new URLs |
| `pipes/catalog/views/__init__.py` | Export 3 new view classes |
| `pipes/catalog/views/CatalogCreateView.py` | New |
| `pipes/catalog/views/CatalogDetailView.py` | New |
| `pipes/catalog/views/CatalogUpdateView.py` | New |
| `pipes/catalog/views/CatalogAccessGroupAddView.py` | New — mirrors `EntityAccessGroupAddView` for `Catalog` |
| `pipes/catalog/views/CatalogAccessGroupRevokeView.py` | New — mirrors `EntityAccessGroupRevokeView` for `Catalog` |
| `pipes/catalog/templates/catalog-create.html` | New |
| `pipes/catalog/templates/catalog-detail.html` | New |
| `pipes/catalog/templates/catalog-list.html` | Update `+ Catalog` href; update breadcrumb |
| `pipes/catalog/templates/catalog-left-sidebar.html` | Update `catalog_list` URL reference |
| `docs/ADRs/0012-catalog-design.md` | Update URL structure + new sections |

---

## Constraints & Notes

- Item picker modal is client-side only (no HTMX fetch needed — all visible items loaded at page load into the modal, filtered via JS search). Acceptable because catalog item counts are small.
- Groups and item assignments live in the DOM as hidden inputs until Save — no intermediate persistence.
- A group with items cannot be silently deleted; the "Remove group" checkbox in the form makes it explicit. On Save, the group's items are moved to ungrouped (not removed from the catalog).
- `CatalogGroup` ordering uses `order` field — new groups get `order = max + 1`.
