# ADR 0016 — Catalog Curation Lifecycle

**Date:** 2026-07-24
**Updated:** 2026-07-27
**Status:** Accepted

---

## Context

Catalog items are created via the config intake flow (ADR 0005, ADR 0012): a user submits a
TOML/JSON/YAML config file containing `[[catalog_models]]` or `[[catalog_datasets]]` blocks, and
`_ingest_catalog_items()` creates `Entity` + `EntityVersion` + `CatalogItem` rows atomically.
The submitter is often not a catalog curator — they may be a modeler or data producer who knows
their tool or dataset but lacks the curation context to write a complete, accurate, and
standardized catalog entry.

There is no intermediate step between submission and public visibility. An item submitted via
config is immediately visible to everyone with access to any containing `Catalog`. This means
incomplete, inconsistently formatted, or inaccurate metadata goes live with no review.

PIPES needs a curation lifecycle: a mechanism for catalog admins to review submitted items, enrich
or correct their metadata, and explicitly mark them ready for public display. Items not yet curated
must be hidden from non-admin users.

---

## Decision

### 1. Curation Status on `CatalogItem`

A `status` field is added to `CatalogItem` as a `CharField` with three choices via
`TextChoices`:

```python
class CatalogItem(models.Model):
    class Status(models.TextChoices):
        UNCURATED   = 'uncurated',   'Uncurated'
        IN_CURATION = 'in_curation', 'In Curation'
        CURATED     = 'curated',     'Curated'

    status = CharField(max_length=20, choices=Status.choices, default=Status.UNCURATED)
```

| Value | Label | Meaning |
|-------|-------|---------|
| `uncurated` | Uncurated | Default on ingestion — not yet reviewed |
| `in_curation` | In Curation | Admin has begun reviewing |
| `curated` | Curated | Approved and visible to all eligible users |

**Default:** `uncurated`. The `_ingest_catalog_items()` helper requires no change — the field
default handles it.

**No status on `Entity` or `EntityVersion`.** The curation lifecycle is catalog-specific
(an entity could theoretically appear in multiple catalogs with different curation states), so
status belongs on `CatalogItem`, not the generic domain layer.

**Rejection is implicit.** Items not advanced to `curated` remain `uncurated` or `in_curation`
and are invisible to non-admin users. There is no explicit `rejected` state — a declined item is
simply left in `uncurated` and the submitter can re-submit a corrected config.

---

### 2. `EntityVersion.metadata` Mutability

During curation, an admin may correct or enrich the item's metadata fields (name, description,
type, format, etc.). These edits update `EntityVersion.metadata` in place via `save()`. No new
`EntityVersion` row is created — curation is an enrichment step, not a new publication event.
The `version` counter and `is_current` flag are unchanged.

A curator who needs a full re-publication (e.g. the submitter re-submits a corrected config)
creates a new `CatalogItem` pointing to a new `EntityVersion` via the normal config intake flow.

---

### 3. Visibility Filter

`get_visible_catalog_items(user, kind)` in `pipes/catalog/utils.py` gains a `curated_only=True`
keyword parameter:

```python
def get_visible_catalog_items(user, kind, curated_only=True):
    base_qs = CatalogItem.objects.filter(entity__kind=kind)
    if curated_only:
        base_qs = base_qs.filter(status=CatalogItem.Status.CURATED)
    # ... existing visibility logic unchanged ...
```

When `curated_only=True` (the default), the queryset is pre-filtered to `status='curated'`
before the existing RBAC visibility rules are applied. When `curated_only=False`, all statuses
pass through — used exclusively by admin views.

Each calling view computes `is_admin` locally (as it does today) and passes
`curated_only=not is_admin`. This keeps admin-check logic in the view layer.

**`CatalogView` (landing page) always passes `curated_only=True`** regardless of user — the
public landing page shows only curated items even to superusers.

**`CatalogBrowseView`** filters `CatalogGroup.items` and `Catalog.items` directly via a
`Q(status=CatalogItem.Status.CURATED)` filter on the item querysets (it does not use
`get_visible_catalog_items()`), applying the same `is_admin` logic.

---

### 4. Curation Edit Page

`CatalogItemEditView` at:

```
GET/POST  /catalog/models/<pk>/edit/    → catalog_model_edit
GET/POST  /catalog/datasets/<pk>/edit/  → catalog_dataset_edit
```

The `kind` is passed as a URL extra-kwargs dict (`{'kind': 'catalog_model'}`) so a single view
class handles both item types.

**Access:** `LoginRequiredMixin` + 403 if the user's role on the item is below Admin (level 4).
The view resolves the item with `curated_only=False` so admins can open uncurated items.

**GET:** Renders `catalog-item-edit.html` with the current `EntityVersion.metadata` pre-populated
into form fields and the current `CatalogItem.status` selected.

**POST:** Validates `status` is a known choice; updates `entity_version.metadata` in place and
saves `catalog_item.status` + `catalog_item.note` in a single `transaction.atomic()` block;
redirects to the item detail page.

The editable fields per kind are limited to the primary descriptive fields:

| Kind | Editable fields |
|------|----------------|
| `catalog_model` | `name`, `display_name`, `catalog_schema`, `schema_version`, `type`, `description` |
| `catalog_dataset` | `name`, `display_name`, `description`, `version`, `previous_version`, `data_format`, `resource_url` |

Structured sub-fields (`requirements`, `other`, `location`, `temporal_info`, `spatial_info`,
`source_code`, etc.) are not editable via this form — they are set at submission time and can
only be updated via a new config submission.

**Entry point:** Admin-only "Edit & Curate" item in the Actions dropdown on
`CatalogModelDetailView` and `CatalogDatasetDetailView`.

---

### 5. Status Badges

Status is surfaced as colour-coded badges across catalog UI surfaces:

| Status | Colour | Hex |
|--------|--------|-----|
| `uncurated` | Grey | `#626D72` |
| `in_curation` | Blue | `#0079C2` |
| `curated` | Green | `#7DA544` |

Badge placement:
- **Detail pages** (`catalog-model-detail.html`, `catalog-dataset-detail.html`): next to the
  item title in the page header — visible to all users who can see the item (non-admins only
  ever see `curated` items so the badge is for admin context only in practice)
- **List views** (`catalog-model-list.html`, `catalog-dataset-list.html`): a Status column
  visible to all users, positioned before the Description column. Non-admin users only ever see
  `curated` items so the column will always show "Curated" for them. Grid view also shows the
  status badge on each card.
- **Browse view** (`catalog-browse.html`): a small badge after the item name in both list and
  grid modes, shown only when `is_admin` is `True`
- **Catalog detail page** (`catalog-detail.html`): a Status column in the Ungrouped Items and
  Grouped Items tables (both admin and non-admin variants), positioned before the Description
  column

---

### 6. Access Control Summary

| Action | Required role |
|--------|--------------|
| View `curated` items | Any user (including anonymous for public catalogs) |
| View `uncurated` / `in_curation` items | Admin (level 4) on the catalog or entity |
| Open edit page | Admin (level 4) |
| Save metadata edits + status change | Admin (level 4) |

Role resolution follows the existing `get_user_role_on_catalog_item()` hierarchy:
CatalogGroup binding → Catalog binding → Entity `UserResourceBinding`.

**Note:** On list views (`CatalogModelListView`, `CatalogDatasetListView`), `is_admin` is determined
by `user.is_superuser` only. Role-based admins (level 4 via `GroupResourceBinding`) are treated as
non-admins on list views because there is no single item to resolve the role against.

---

## Consequences

- `CatalogItem` gains a `status` CharField; one new migration (`0002_catalogitem_status`)
- Existing `CatalogItem` rows receive `status='uncurated'` via migration default
- Items ingested after this change default to `uncurated` and are invisible until curated
- `get_visible_catalog_items()` signature gains `curated_only=True` — backward compatible
  (default preserves curated-only behavior; callers that need all statuses opt-in)
- All existing catalog list/browse/landing views updated to pass `curated_only=not is_admin`
- `CatalogItemEditView` added at two URL patterns; `__init__.py` and `urls.py` updated
- `catalog-item-edit.html` template added; five existing catalog templates updated with badges
  and edit entry points
- `EntityVersion.metadata` is intentionally mutable; curation edits update it in place without
  incrementing the version counter
- Structured sub-fields are not editable via the curation form — re-submission via config is
  the path for those changes
