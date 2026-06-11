# ADR 0007 — Default Family

**Date:** 2026-06-04
**Updated:** 2026-06-09, 2026-06-11
**Status:** Accepted

---

## Context

PIPES uses `Entity(family, kind)` as the universal domain object (ADR 0004). The `family`
field is a plain string that identifies which contrib package governs validation,
labels, and UI for that entity. The `default` family is the PIPES built-in — it ships
with the codebase and defines seven kinds: `project`, `project_run`, `model`, `model_run`,
`dataset`, `task`, and `team`.

This ADR documents:

1. The `default` family registration and kind definitions
2. The project listing page — URL, layout, RBAC filter, search, pagination
3. The project overview page — URL, layout, collaborators, RBAC
4. The project left sidebar — static navigation template
5. Additional views: pipeline, timeline, milestone list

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
    {"kind": "project",     "label": "Project",     "label_plural": "Projects"},
    {"kind": "project_run", "label": "Project Run", "label_plural": "Project Runs"},
    {"kind": "model",       "label": "Model",       "label_plural": "Models"},
    {"kind": "model_run",   "label": "Model Run",   "label_plural": "Model Runs"},
    {"kind": "dataset",     "label": "Dataset",     "label_plural": "Datasets"},
    {"kind": "task",        "label": "Task",        "label_plural": "Tasks"},
    {"kind": "team",        "label": "Team",        "label_plural": "Teams"}
  ]
}
```

`DefaultValidator` (at `pipes/family/contrib/default/validators/DefaultValidator.py`) is
an orchestrator — not a `BaseValidator` subclass — that validates all kinds present in a
single config file in hierarchy order, fail-fast. See ADR 0008 for the full validator design.

Schemas live in `pipes/family/contrib/default/schemas/` as flat Python modules
(`project.py`, `project_run.py`, `model.py`, `model_run.py`, `dataset.py`, `team.py`).
Shared base types (`Person`, `SourceCode`) live in `pipes/family/common/schemas.py`.

---

### 2. Project Listing Page

**URL:** `GET /myspace/projects/`
**View:** `pipes.family.views.project.ProjectListView`
**Template:** `pipes/family/templates/project/project-list.html`
**URL name:** `project_list`

The view is scoped to `family='default'` and `kind='project'` via `kwargs` in the URL
configuration. Left sidebar: `myspace-left-sidebar.html`.

#### Layout

Standard three-column layout from `base.html`. Breadcrumb: `MySpace / Projects`.
Left sidebar: `myspace-left-sidebar.html`.

Main content:

- Page header with title (`My <kind>s`) and two action buttons:
  - **Create via Config** — blue (`#0079C2`), links to `config_record_create`
  - **Create via Diagram** — outline secondary, links to `diagram_record_create`
- Search box (`?q=`) above the table, hidden when no entities exist and no query is active.
- Entities table with columns: Name (links to overview), Title, Owner, Created, Access Groups.
- Pagination at 50 rows per page. `?q=` and `?page=` compose.

#### RBAC Filter

`ProjectListView._accessible_entities(user, family, kind)` returns only entities the user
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

### 3. Project Overview Page

**URL:** `GET /project/<pk>/overview/`
**View:** `pipes.family.views.project.ProjectOverviewView`
**Template:** `pipes/family/templates/project/project-overview.html`
**URL name:** `project_overview`

#### Breadcrumb

```
MySpace / <kind plural> / <entity name>
```

All three segments are links. The final segment links to the current overview URL and
is marked `aria-current="page"`.

#### Layout

Standard three-column layout. Left sidebar: `project-left-sidebar.html` (static, see §4).
Main content: two-column grid (`col-lg-8` / `col-lg-4`).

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

### 4. Project Left Sidebar

**Template:** `pipes/family/templates/project/project-left-sidebar.html`

The project left sidebar is a static template included in all project sub-pages
(`project/project-overview.html`, `project/project-pipeline.html`, `project/project-timeline.html`). It renders
three sections — **Current Project**, **Modeling**, and **Data** — each as a Bootstrap
nav-pills list.

The only working link is **Overview**, which resolves to `project_overview` using
`entity.pk` from the view context. All other links point to `#` until their views are
implemented. Active state is set via `request.resolver_match.url_name` comparison in the
template — no context variable needed from the view.

The sidebar groups are:

| Section | Items |
|---------|-------|
| Current Project | Overview, Pipeline, Project Runs, Timeline, Teams |
| Modeling | Models, CoSimulations, Model Runs, CoSimulation Runs, Handoffs |
| Data | Datasets, Tasks |

No `nav_items` context variable is passed from any view — the sidebar is self-contained.

---

### 5. Additional Views

**Pipeline:** `GET /project/<pk>/pipeline/` — `pipes.family.views.project.ProjectPipelineView`, template
`project/project-pipeline.html`, URL name `entity_pipeline`. Renders the project's DAG pipeline diagram.

**Timeline:** `GET /project/<pk>/timeline/` — `pipes.family.views.project.ProjectTimelineView`, template
`project/project-timeline.html`, URL name `entity_timeline`. Renders the project's milestone timeline.

**Milestone List:** `GET /myspace/milestones/` — `pipes.family.views.project.ProjectMilestoneListView`, template
`project/project-milestone-list.html`, URL name `project_milestone_list`. Lists all milestones across
projects the user has access to, split into upcoming and completed.

---

## Consequences

- `ProjectListView` and `ProjectOverviewView` are scoped to `family='default'` and
  `kind='project'`. Other entity kinds (`project_run`, `model`, `team`, etc.) will have
  their own dedicated views and templates when implemented.
- The project left sidebar (`project-left-sidebar.html`) is static — no `nav_items`
  context variable or DB query required. New sidebar links are added directly to the
  template when their views are implemented.
- `Entity.is_active` and `Entity.is_public` are rendered as display-only badges. Toggling
  via the UI is deferred.
- Create, update, and delete flows for individual entity kinds are deferred; they are
  handled via config intake (ADR 0005) or diagram intake.
- The `Owner` column on the listing page reads `metadata['owner']` (a `PersonSchema` JSON
  blob). No join is needed — the value is denormalized in the `metadata` JSONField.
