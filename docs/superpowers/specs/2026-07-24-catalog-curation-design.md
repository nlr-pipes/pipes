# Catalog Curation Design

**Date:** 2026-07-24
**Status:** Approved

---

## Overview

Catalog items (models and datasets) are created via the config intake flow. After ingestion they
enter a curation lifecycle before becoming visible to users. Curation is a post-ingestion step:
an Admin reviews and optionally edits the item's metadata, then marks it curated. Non-curated
items are hidden from all browse and list views for non-admin users.

---

## 1. Data Model

### `CatalogItem.status`

Add a `status` CharField to `CatalogItem` with three choices:

```python
class CatalogItem(models.Model):
    class Status(models.TextChoices):
        UNCURATED   = 'uncurated',   'Uncurated'
        IN_CURATION = 'in_curation', 'In Curation'
        CURATED     = 'curated',     'Curated'

    # ... existing fields ...
    status = CharField(max_length=20, choices=Status.choices, default=Status.UNCURATED)
```

- Ingestion (`_ingest_catalog_items`) sets `status='uncurated'` via the field default — no change
  to calling code.
- Rejection is implicit: items that are not advanced to `curated` remain `uncurated` or
  `in_curation` and are not visible to non-admin users.
- No changes to `Entity`, `EntityVersion`, or any other model.
- One new migration on `pipes/catalog`.

### `EntityVersion.metadata` mutability

`EntityVersion.metadata` is a `JSONField`. Curator edits update it in place via `save()`. No new
`EntityVersion` row is created. Curation is a correction/enrichment step, not a new publication
event. The `version` counter and `is_current` flag are unchanged.

---

## 2. Visibility

### `get_visible_catalog_items()` filter

The existing helper in `pipes/catalog/utils.py` gains a `curated_only=True` keyword parameter.
When `curated_only=True` (the default), the queryset adds `.filter(status='curated')`. Callers
that need to show all statuses (admin views) pass `curated_only=False`.

Each calling view computes `is_admin` locally (as it already does today) and passes
`curated_only=not is_admin`. This keeps admin-check logic in the view layer rather than
inside the utility function.

Affected surfaces:

| Surface | Change |
|---------|--------|
| `CatalogView` (landing stats + recent entries) | Non-admins see curated only |
| `CatalogModelListView` | Non-admins see curated only |
| `CatalogDatasetListView` | Non-admins see curated only |
| `CatalogBrowseView` | Non-admins see curated only |
| `CatalogDetailView` item picker | Admins only — no change needed |

Admin-visible status badges:

| Status | Badge color |
|--------|-------------|
| `uncurated` | Grey |
| `in_curation` | Blue |
| `curated` | Green |

---

## 3. Curation Edit Page

### URLs

```
GET/POST  /catalog/models/<pk>/edit/    → CatalogItemEditView   (catalog_model_edit)
GET/POST  /catalog/datasets/<pk>/edit/  → CatalogItemEditView   (catalog_dataset_edit)
```

Admin-only (403 otherwise). Resolves `CatalogItem` via `get_visible_catalog_items()` — admins
see all statuses.

### Page layout

Two-column layout matching catalog detail pages:

**Left column:** Editable metadata form fields derived from the item's schema
(`CatalogModelSchema` / `CatalogDatasetSchema`). Each field rendered as an appropriate input
(text, textarea, select). Pre-populated from `entity_version.metadata`.

**Right column:**
- Status card — three-state selector (`Uncurated` / `In Curation` / `Curated`)
- Note field — curator notes (stored on `CatalogItem.note`, existing field)
- Record Info card — created by, created at, link to source config

**Page header:** Back button (`history.back()`, fallback to detail page) + item name + current
status badge.

**Save button:** Single "Save" commits both metadata edits and status change in one POST.
Updates `entity_version.metadata` in place and `catalog_item.status`.

### Entry point from detail page

`CatalogModelDetailView` / `CatalogDatasetDetailView` gains an Admin-only "Edit & Curate" item
in the existing Actions dropdown, linking to the edit page. The detail page also gains a status
badge next to the item title — visible to all users who can see the item (non-admins always see
`curated` items so the badge is informational for admins only).

---

## 4. Access Control

| Action | Required role |
|--------|--------------|
| View curated items | Any user (including anonymous for public catalogs) |
| View uncurated/in-curation items | Admin (level 4) on the catalog or entity |
| Open edit page | Admin (level 4) |
| Edit metadata + change status | Admin (level 4) |

Role resolution follows existing `get_user_role_on_catalog_item()` logic (CatalogGroup binding →
Catalog binding → Entity URB).

---

## 5. Affected Files

| File | Change |
|------|--------|
| `pipes/catalog/models.py` | Add `Status` choices + `status` field to `CatalogItem` |
| `pipes/catalog/migrations/000X_catalogitem_status.py` | New migration |
| `pipes/catalog/utils.py` | Filter `get_visible_catalog_items()` by `status='curated'` for non-admins |
| `pipes/catalog/views/CatalogItemEditView.py` | New view |
| `pipes/catalog/urls.py` | Two new URL patterns |
| `pipes/catalog/templates/catalog-item-edit.html` | New template |
| `pipes/catalog/templates/catalog-model-detail.html` | Add status badge + "Edit & Curate" action |
| `pipes/catalog/templates/catalog-dataset-detail.html` | Add status badge + "Edit & Curate" action |
| `pipes/catalog/templates/catalog-model-list.html` | Add status badge column for admins |
| `pipes/catalog/templates/catalog-dataset-list.html` | Add status badge column for admins |
| `pipes/catalog/templates/catalog-browse.html` | Add status badge for admins |
| `docs/ADRs/0012-catalog-design.md` | Document curation lifecycle |
| `CLAUDE.md` | Update catalog app description |

---

## 6. Out of Scope

- Email notifications to submitters when their item is curated or left uncurated
- Bulk curation actions (approve/reject multiple items at once)
- Curation history / audit log of who changed status and when
- Re-submission flow after implicit rejection (submitter creates a new config and re-submits)
