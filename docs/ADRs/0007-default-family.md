# ADR 0007 — Default Family

**Date:** 2026-06-04
**Updated:** 2026-06-09
**Status:** Accepted

---

## Context

PIPES uses `Entity(family, kind)` as the universal domain object (ADR 0004). The `family`
field is a plain string that identifies which contrib package governs validation,
labels, and UI for that entity. The `default` family is the PIPES built-in — it ships
with the codebase and defines six kinds: `project`, `projectrun`, `model`, `modelrun`,
`dataset`, and `task`.

This ADR documents:

1. The `default` family registration and kind definitions
2. The entity listing page — URL, layout, RBAC filter, search, pagination
3. The entity overview page — URL, layout, collaborators, RBAC
4. The left sidebar — family-driven navigation via `FamilyKind`
5. URL redirect shims for legacy `/myspace/projects/` and `/myspace/milestones/` paths

---

## Decision

### 1. Default Family Registration

The `default` family is defined in `pipes/family/contrib/default/registry.json` and
synced to the DB via `python manage.py sync_families`. It produces one `Family` row
and six `FamilyKind` rows:

```json
{
  "name": "default",
  "display_name": "Default",
  "validator": "pipes.family.contrib.default.validators.DefaultValidator",
  "version": "1.0.0",
  "kinds": [
    {"kind": "project",  "label": "Project",     "label_plural": "Projects"},
    {"kind": "projectrun", "label": "Project Run",  "label_plural": "Project Runs"},
    {"kind": "model",    "label": "Model",        "label_plural": "Models"},
    {"kind": "modelrun", "label": "Model Run",    "label_plural": "Model Runs"},
    {"kind": "dataset",  "label": "Dataset",      "label_plural": "Datasets"},
    {"kind": "task",     "label": "Task",         "label_plural": "Tasks"}
  ]
}
```

The `DefaultValidator` (at `pipes/family/contrib/default/validators/DefaultValidator.py`)
handles config intake, dispatching on `kind` (e.g. `kind='project'`), validating against
`ProjectSchemaV1` (Pydantic) and enforcing business rules (e.g. `scheduled_start` before
`scheduled_end`).

Schemas live in `pipes/family/contrib/default/schemas/`. Shared base types (e.g.
`PersonSchema`) live in `pipes/family/common/schemas.py`.

---

### 2. Entity Listing Page

**URL:** `GET /myspace/entities/<family>/<kind>/`
**View:** `pipes.family.views.EntityListView`
**Template:** `pipes/family/templates/entity-list.html`
**URL name:** `entity_list`

The URL accepts `family` and `kind` as path parameters, making the view work for any
registered family and kind — not just `default/project`.

#### Layout

Standard three-column layout from `base.html`. Breadcrumb: `MySpace / <kind plural>`.
Left sidebar: `myspace-left-sidebar.html`.

Main content:

- Page header with title (`My <kind>s`) and two action buttons:
  - **Create via Config** — blue (`#0079C2`), links to `config_record_create`
  - **Create via Diagram** — outline secondary, links to `diagram_record_create`
- Search box (`?q=`) above the table, hidden when no entities exist and no query is active.
- Entities table with columns: Name (links to overview), Title, Owner, Created, Access Groups.
- Pagination at 50 rows per page. `?q=` and `?page=` compose.

#### RBAC Filter

`EntityListView._accessible_entities(user, family, kind)` returns only entities the user
has at least `Viewer` access to:

- Direct `UserResourceBinding` on the `Entity`
- `GroupMembership` in any `AccessGroup` bound via `GroupResourceBinding` on the `Entity`

Superusers bypass the filter and see all entities of the given `(family, kind)`.

#### Access Groups Column

Resolved in `get_context_data` via a single bulk `GroupResourceBinding` query for all
entities on the current page, then attached as `entity.access_groups`. Avoids N+1 queries.
Each group name links to `access_group_detail`.

#### Search

`?q=` filters case-insensitively across `versions__metadata__name`, `title`,
`owner__first_name`, `owner__last_name` (OR'd, `.distinct()`).

---

### 3. Entity Overview Page

**URL:** `GET /entity/<pk>/overview/`
**View:** `pipes.family.views.EntityOverviewView`
**Template:** `pipes/family/templates/entity-overview.html`
**URL name:** `entity_overview`

#### Breadcrumb

```
MySpace / <kind plural> / <entity name>
```

All three segments are links. The final segment links to the current overview URL and
is marked `aria-current="page"`.

#### Layout

Standard three-column layout. Left sidebar: `entity-left-sidebar.html` (family-driven,
see §5). Main content: two-column grid (`col-lg-8` / `col-lg-4`).

**Page header** (full width):
- Entity name as `h4 fw-semibold` with inline status badges:
  - `is_active`: green (`#7DA544`) **Active** / dark gray (`#626D72`) **Inactive**
  - `is_public`: blue (`#0079C2`) **Public** / dark gray (`#626D72`) **Private**
- `metadata.title` as muted subtitle if present.

**Left column (`col-lg-8`) — Entity Information table:**

A single `table-bordered` table (`.proj-info-table` from `family.css`) with a fixed
`220px` first column. Section header rows use `table-light` background. Sections rendered
when non-empty: Description, Owner, Schedule, Milestones, Assumptions, Requirements,
Scenarios, Sensitivities.

**Right column (`col-lg-4`) — Creator & Collaborators:**

| Card | Content |
|------|---------|
| Creator | `entity.created_by` full name or email; `created_at`, `updated_at` |
| Collaborators | User / Role / Group table for all users with access. Admin users see a **Manage** button that opens the HTMX collaborators modal. |

#### Collaborators Context (`_collaborators_context`)

Built in two bulk queries to avoid N+1:

1. Fetch all `GroupResourceBinding`s for the entity.
2. Fetch all `GroupMembership`s for the bound group IDs, bucketed by `group_id`.

`collaborator_rows` is a list of dicts (`user`, `role`, `group`), deduplicated by
`(user_id, group_id)`, sorted by `(user.email, group.name)`.

#### Access Groups Modal

Admin users (`user_has_role_on_object(..., min_level=4)`) see a **Manage** button in
the Collaborators card header. It opens a Bootstrap modal containing the HTMX
collaborators partial (`partials/entity-collaborators.html`):

- Lists current `GroupResourceBinding`s with a per-group revoke button.
- Group selector to add a new binding from the requesting user's own groups.
- Add/revoke POST to `entity_access_group_add` / `entity_access_group_revoke`.
- Partial re-renders in-place via HTMX (`hx-target`, `hx-swap="outerHTML"`).
- On modal close, if any HTMX request completed (`htmx:afterRequest` sets
  `modal.dataset.changed = 'true'`), the page reloads to reflect updated data.

#### Authorization

- `LoginRequiredMixin` enforces authentication.
- Non-superusers with no binding at level ≥ 1 receive `PermissionDenied` (HTTP 403).
- `is_admin` context flag: `user_has_role_on_object(user, entity, min_level=4)`.

---

### 4. Family-Driven Left Sidebar

**Template:** `pipes/family/templates/entity-left-sidebar.html`

The sidebar is built dynamically from `FamilyKind` rows for the current entity's family,
passed via `ctx['nav_items']` from `EntityOverviewView` (and `EntityAttributeListView`).

`_nav_items_for_family(family)` queries `FamilyKind.objects.filter(family=family)` and
builds a list of dicts:

```python
{
    'family': family,
    'kind': fk.kind,
    'label': fk.label or fk.kind,
    'label_plural': fk.label_plural or fk.label or fk.kind,
    'icon': fk.icon or '',
    'attrs': [],
}
```

Each nav item links to `entity_list` for that `(family, kind)`. The active item is
highlighted when `item.kind == entity.kind`. Sub-items (`attrs`) link to
`entity_attribute_list` for cross-entity attribute views (e.g. milestones).

Adding or renaming a kind in `registry.json` and re-running `sync_families` automatically
updates the sidebar for all families — no template changes required.

---

### 5. Additional Views

**Pipeline:** `GET /entity/<pk>/pipeline/` — `EntityPipelineView`, template
`entity-pipeline.html`. Renders the entity's DAG pipeline diagram.

**Timeline:** `GET /entity/<pk>/timeline/` — `EntityTimelineView`, template
`entity-timeline.html`. Renders the entity's milestone timeline.

**Attribute List:** `GET /myspace/entities/<family>/<kind>/<attr>/` —
`EntityAttributeListView`. Renders a cross-entity list of a specific metadata array
attribute (e.g. all `milestones` across projects).

Both pipeline and timeline use `EntityContextMixin` to resolve `entity` from a `?k=<pk>`
query parameter.

---

### 6. URL Redirect Shims

Legacy URL paths are preserved as permanent redirects to avoid breaking existing bookmarks:

| Legacy URL | Redirects to |
|---|---|
| `/myspace/projects/` | `/myspace/entities/default/project/` |
| `/myspace/milestones/` | `/myspace/entities/default/project/milestones/` |

These are `RedirectView`s defined in `pipes/domain/urls.py` using `reverse_lazy`.

---

## Consequences

- `EntityListView` and `EntityOverviewView` are fully generic — the same views serve all
  families and kinds. Family-specific rendering is achieved by overriding templates in
  `pipes/family/contrib/<family>/templates/` and relying on Django's template loader
  precedence.
- The left sidebar reflects the live DB state of `FamilyKind`. A `sync_families` run is
  required after changing `registry.json`.
- `Entity.is_active` and `Entity.is_public` are rendered as display-only badges. Toggling
  via the UI is deferred.
- Create, update, and delete flows for individual entity kinds are deferred; they are
  handled via config intake (ADR 0005) or diagram intake.
- The `Owner` column on the listing page reads `metadata['owner']` (a `PersonSchema` JSON
  blob). No join is needed — the value is denormalized in the `metadata` JSONField.
