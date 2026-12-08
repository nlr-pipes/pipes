# ADR 0019 — Catalog REST API

**Status:** Accepted
**Created:** 2026-08-07
**Updated:** 2026-08-17, 2026-10-30, 2026-11-22, 2026-12-03

---

## Context

The catalog surfaces (models, datasets, catalogs, groups) are served entirely through server-rendered Django views. No REST API exists for catalog data. Users need to query the catalog from scripts, the CLI, and future UI features without scraping HTML. This ADR defines the read-only Catalog REST API that serves all three consumers. Write operations (curation status changes, item ingestion, catalog membership management) are deferred — ingestion already exists via `POST /api/config/submit/` (ADR 0005).

---

## Decision

### Resources and URL structure

Six read-only endpoints under `/api/` (groups endpoint disabled pending a use case):

| Method | URL | Description |
|--------|-----|-------------|
| `GET` | `/api/catalogs/` | List catalogs visible to the caller |
| `GET` | `/api/catalogs/<pk>/` | Catalog detail with `item_count` and `groups` |
| `GET` | `/api/catalogs/<pk>/items/` | Items within a catalog (slim; `?full=true` for full) |
| `GET` | `/api/catalogs/<pk>/groups/` | Groups within a catalog — **disabled**, re-enable when a use case arises |
| `GET` | `/api/catalog/items/` | All visible items across all catalogs (slim; `?full=true` for full) |
| `GET` | `/api/catalog/items/<pk>/` | Item detail (always includes full metadata) |

`catalog` (singular) is used for the item resource namespace; `catalogs` (plural) for the container resource — consistent with the existing web URL conventions.

### Unified items endpoint

`CatalogItem` entries for both entity kinds (`catalog_model`, `catalog_dataset`) are served from a single `/api/catalog/items/` endpoint. Callers filter by kind rather than hitting separate URLs. This matches the underlying data model and avoids duplicating endpoint surface area.

### Query parameters

**`GET /api/catalog/items/`:**

| Parameter | Values | Description |
|-----------|--------|-------------|
| `kind` | `catalog_model`, `catalog_dataset` | Filter by entity kind |
| `status` | `curation_required`, `in_curation`, `version_curated` | Filter by the copy's status; any other value returns 400 `invalid_status` |
| `family` | family slug | Filter by entity family |
| `full` | `true` | Include full item: `note`, `group`, and `metadata` (the live copy) |
| `q` | search string | Case-insensitive search across the live metadata only; pending content is never searched |

**`GET /api/catalogs/<pk>/items/`:** `status`, `full` and `q` as above.

**`GET /api/catalogs/`:**

| Parameter | Values | Description |
|-----------|--------|-------------|
| `family` | family slug | Filter to catalogs that contain at least one item from this family |

No pagination.

### Response shapes

Each item is one per-catalog `CatalogItem` copy (ADR 0029). The same entity in two catalogs appears as two rows.

**Slim item (list default):**
```json
{
  "id": 42,
  "catalog": {"id": 1, "name": "Main Catalog"},
  "kind": "catalog_model",
  "family": "default",
  "name": "NEMS Model",
  "description": "National Energy Modeling System",
  "status": "version_curated",
  "approved_public": false,
  "has_pending_update": true,
  "created_at": "2026-01-15T10:30:00Z",
  "logo": "https://<bucket>.s3.amazonaws.com/catalog-logos/catalogitem/42/<hex>.png"
}
```
`logo` is the absolute URL of the logo image PIPES hosts for the live copy, or `null` (no live copy or no logo); the pending logo is never returned. It is not the metadata `logo_url`, which is the remote source URL (ADR 0040).
`name` and `description` come from the live copy, falling back to the entity name and `""` for a status-only row. `has_pending_update` is true when the row has both a live and a pending copy. Pending content is never returned.

**Full item (detail endpoint, or list with `?full=true`):** the slim fields plus `note` (the append-only history log, which names curators and holds comments; returned only to a caller who passes `can_see_pending` for that item — a Curator at the item's scope, a catalog Admin, or a superuser — and `null` for everyone else, including anonymous callers, plain bound Viewers and logged-in viewers of a public catalog, matching the web UI showing History only to the same viewers; ADR 0029 §6), `group` (group summary or `null`) and `metadata` (the live copy, `null` for a status-only row).

**Catalog list item:**
```json
{
  "id": 1,
  "name": "Main Catalog",
  "description": "Primary model and dataset registry.",
  "is_public": true,
  "created_at": "2026-01-01T00:00:00Z",
  "logo": null
}
```
The catalog list and detail responses carry `logo` (absolute URL of the catalog logo or `null`).

**Catalog detail (`GET /api/catalogs/<pk>/`)** returns catalog fields, `item_count` (live copies the caller can see; status-only rows are not counted) and a flat `groups` list.

**Catalog items (`GET /api/catalogs/<pk>/items/`)** returns catalog fields (without `item_count` and `groups`) plus a flat `items` list of slim (or full) rows, each with a `group` field (summary dict from the item's group, or `null`).

### Authorization

Mirrors web RBAC via `get_visible_catalogs()` and `live_items()` / `status_visible_items()` (`pipes/catalog/helpers/visibility.py`):

| Caller | Visible items |
|--------|---------------|
| Unauthenticated | Live copies that are `approved_public` in public catalogs |
| Authenticated | Live copies in catalogs they can see, plus status-only rows (`metadata: null`) in catalogs they are RBAC-bound to |
| Django superuser | Every non-archived row |

Archived rows are never returned. Item detail returns 404 for an item the caller cannot see.

### Authentication

All endpoints use:

```python
authentication_classes = [APIKeyAuthentication, SessionAuthentication]
permission_classes = []  # unauthenticated allowed — visibility filtered in queryset
```

`permission_classes = []` is intentional: all endpoints allow anonymous access with filtered results (public-only). Catalog data is designed to be publicly browsable — the web `CatalogItemDetailView` is accessible without login too. Authenticated callers receive additional visibility based on their RBAC bindings.

### Error response shape

All Catalog API error responses use a consistent two-field shape:

```json
{
  "error": "not_found",
  "message": "CatalogItem with id=99 does not exist."
}
```

`error` is a snake_case machine-readable code; `message` is human-readable. This shape is the baseline for all future PIPES API ADRs. Existing pipeline and config API error shapes are not retrofitted.

Standard HTTP status codes: `200` success, `400` bad request, `403` forbidden, `404` not found.

### OpenAPI documentation

All endpoints are annotated with `@extend_schema` decorators (drf-spectacular) so they appear correctly in `GET /api/docs/` (Redoc). Response serializers are defined for all shapes. This is a requirement for all Catalog API views, not optional.

### Implementation location

- API views: `pipes/catalog/apis/`
- URL patterns: registered in `pipes/catalog/urls.py` under the `api/` prefix
- Serializers: `pipes/catalog/serializers.py`

---

## Consequences

- Script and CLI consumers can query catalog data without scraping HTML.
- The `?full=true` flag avoids N+1 round-trips when a caller needs full metadata for many items.
- Authorization is consistent with the web UI — no new visibility rules to maintain.
- Write operations (curation, ingestion via API, catalog membership) are out of scope and deferred to a follow-up ADR.
- The standard error shape defined here becomes the baseline for all future PIPES API ADRs.
- `item_count` counts live copies visible to the caller, so it can be lower than the number of rows `/api/catalogs/<pk>/items/` returns for bound viewers (status-only rows).
