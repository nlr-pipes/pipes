# ADR 0019 — Catalog REST API

**Status:** Accepted
**Created:** 2026-08-07
**Updated:** 2026-08-07

---

## Context

The catalog surfaces (models, datasets, catalogs, groups) are served entirely through server-rendered Django views. No REST API exists for catalog data. Users need to query the catalog from scripts, the CLI, and future UI features without scraping HTML. This ADR defines the read-only Catalog REST API that serves all three consumers. Write operations (curation status changes, item ingestion, catalog membership management) are deferred — ingestion already exists via `POST /api/config/submit/` (ADR 0005).

---

## Decision

### Resources and URL structure

Six read-only endpoints under `/api/`:

| Method | URL | Description |
|--------|-----|-------------|
| `GET` | `/api/catalogs/` | List catalogs visible to the caller |
| `GET` | `/api/catalogs/<pk>/` | Catalog detail |
| `GET` | `/api/catalogs/<pk>/items/` | Items within a catalog (slim; `?metadata=true` for full) |
| `GET` | `/api/catalogs/<pk>/groups/` | Groups within a catalog (read-only) |
| `GET` | `/api/catalog/items/` | All visible items across all catalogs (slim; `?metadata=true` for full) |
| `GET` | `/api/catalog/items/<pk>/` | Item detail (always includes full metadata) |

`catalog` (singular) is used for the item resource namespace; `catalogs` (plural) for the container resource — consistent with the existing web URL conventions.

### Unified items endpoint

`CatalogItem` entries for both entity kinds (`catalog_model`, `catalog_dataset`) are served from a single `/api/catalog/items/` endpoint. Callers filter by kind rather than hitting separate URLs. This matches the underlying data model and avoids duplicating endpoint surface area.

### Query parameters

**`GET /api/catalog/items/` and `GET /api/catalogs/<pk>/items/`:**

| Parameter | Values | Description |
|-----------|--------|-------------|
| `kind` | `catalog_model`, `catalog_dataset` | Filter by entity kind |
| `status` | `uncurated`, `in_curation`, `curated` | Filter by curation status (admin-only for non-curated values; see Authorization) |
| `family` | family slug | Filter by entity family |
| `metadata` | `true` | Include full `EntityVersion.metadata` in each list item |

No pagination — the catalog is expected to remain small (dozens to low hundreds of items). Pagination may be added in a future ADR if needed.

### Response shapes

**Slim item (list default):**
```json
{
  "id": 42,
  "kind": "catalog_model",
  "name": "NEMS Model",
  "description": "National Energy Modeling System",
  "status": "curated",
  "created_at": "2026-01-15T10:30:00Z"
}
```
`name` and `description` are extracted from `EntityVersion.metadata`.

**Full item (detail endpoint, or list with `?metadata=true`):**
```json
{
  "id": 42,
  "kind": "catalog_model",
  "name": "NEMS Model",
  "description": "National Energy Modeling System",
  "status": "curated",
  "note": "Reviewed and curated by energy team.",
  "created_at": "2026-01-15T10:30:00Z",
  "catalogs": [
    {"id": 1, "name": "Main Catalog"}
  ],
  "metadata": { }
}
```

**Catalog list item:**
```json
{
  "id": 1,
  "name": "Main Catalog",
  "description": "Primary model and dataset registry.",
  "is_public": true,
  "created_at": "2026-01-01T00:00:00Z"
}
```

**Catalog detail** — adds `groups` (list of group summaries with `id`, `name`, `description`, `order`) and `item_count`.

**Group list item:**
```json
{
  "id": 7,
  "name": "Optimization Models",
  "description": "",
  "order": 1
}
```

### Authorization

Mirrors the existing web RBAC exactly via `get_visible_catalogs()` and `get_visible_catalog_items()` helpers:

| Caller | Visible catalogs | Visible items |
|--------|-----------------|---------------|
| Unauthenticated | `is_public=True` catalogs | `status=curated` only, from public catalogs |
| Authenticated (non-admin) | Catalogs with `GroupResourceBinding` or `UserResourceBinding` | `status=curated` only, from visible catalogs |
| Django superuser | All catalogs | All items; `?status=` filter unrestricted |

Non-admin callers requesting `?status=uncurated` or `?status=in_curation` receive an empty result (not an error) — the visibility filter takes precedence. Catalog-level Admin role holders can see non-curated items via the web UI but not via this API — a follow-up may extend this.

### Authentication

All endpoints use:

```python
authentication_classes = [APIKeyAuthentication, SessionAuthentication]
permission_classes = []  # unauthenticated allowed — visibility filtered in queryset
```

`permission_classes = []` is intentional: all endpoints allow anonymous access with filtered results (public-only). Catalog data is designed to be publicly browsable — the web `CatalogModelDetailView` is accessible without login too. Authenticated callers receive additional visibility based on their RBAC bindings.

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
- The `?metadata=true` flag avoids N+1 round-trips when a caller needs full metadata for many items.
- Authorization is consistent with the web UI — no new visibility rules to maintain.
- Write operations (curation, ingestion via API, catalog membership) are out of scope and deferred to a follow-up ADR.
- The standard error shape defined here becomes the baseline for all future PIPES API ADRs.
- `item_count` in `CatalogDetailSerializer` reflects the total number of items in the catalog regardless of the caller's visibility scope (it counts all M2M entries). Callers should not rely on it matching the count of items returned by `/api/catalogs/<pk>/items/` for non-superusers.
