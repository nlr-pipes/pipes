# ADR 0007 — Default Family

**Date:** 2026-06-04
**Updated:** 2026-06-09, 2026-06-11 (×6), 2026-06-16 (×3), 2026-06-17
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
- Entities table with columns: Name (links to overview), Title, Owner, Scheduled Start, Scheduled End, Actions.
- Pagination at 50 rows per page. `?q=` and `?page=` compose.

#### RBAC Filter

`ProjectListView._accessible_entities(user, family, kind)` returns only entities the user
has at least `Viewer` access to:

- Direct `UserResourceBinding` on the `Entity`
- `GroupMembership` in any `AccessGroup` bound via `GroupResourceBinding` on the `Entity`

Superusers bypass the filter and see all entities of the given `(family, kind)`.

#### Actions Column

The Actions column shows one or two links per row:

- **Config** (`fa-eye` + "Config") — shown only when the project has an associated `ConfigRecord`. Links to `myspace_config_record_create?id=<pk>` (the config record viewer). Resolved via a bulk `ConfigRecord` query in `get_context_data`, annotated as `entity.latest_config` (most recently created config for that entity, or `None`).
- **Pipeline** (`fa-eye` + "Pipeline") — always shown. Links to `entity_pipeline`.

Both links use blue `#0079C2` with underline decoration.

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
MySpace / <kind plural> / Project[<id>]
```

All three segments are links. The final segment links to the current overview URL and
is marked `aria-current="page"`. Entity IDs (PKs) are used rather than names throughout
all project sub-page breadcrumbs for consistency.

#### Layout

Standard three-column layout. Left sidebar: `project-left-sidebar.html` (static, see §4).
Main content: two-column grid (`col-lg-8` / `col-lg-4`).

**Page header** (full width):
- Entity name as `h4 fw-semibold` with inline status badges:
  - `is_active`: green (`#7DA544`) **Active** / dark gray (`#626D72`) **Inactive**
  - `is_public`: blue (`#0079C2`) **Public** / dark gray (`#626D72`) **Private**
- `metadata.title` as muted subtitle if present.
- **Actions dropdown** (top-right, Admin only) — `btn-outline-secondary` with blue gear icon,
  consolidates all page-level actions into three sections:
  - **Project** — Update Project (disabled, coming soon)
  - **Pipeline** — Add Project Run (disabled, coming soon)
  - **Access** — Manage Access (opens access groups modal)
  - **Danger Zone** — Delete Project (opens delete confirmation modal)

**Left column (`col-lg-8`) — Entity Information table:**

A single `table-bordered` table (`.proj-info-table` from `family.css`) with a fixed
`220px` first column. Section header rows use `table-light` background. Sections rendered
when non-empty: Description, Owner, Schedule, Milestones, Assumptions, Requirements,
Scenarios, Sensitivities.

**Right column (`col-lg-4`) — cards (top to bottom):**

| Card | Content |
|------|---------|
| Sources | Config and diagram records that created this entity. |
| Collaborators | User / Role / Group table — shows only group-membership rows (not `UserResourceBinding` auto-bindings). |
| Record Info | Creator, created date, last updated date. |

Project runs are listed on the dedicated `ProjectRunListView` (see §5).

#### Collaborators Context (`collaborators_context`)

Built in two bulk queries to avoid N+1:

1. Fetch all `GroupResourceBinding`s for the entity.
2. Fetch all `GroupMembership`s for the bound group IDs, bucketed by `group_id`.

`collaborator_rows` is a list of dicts (`user`, `role`, `group`), deduplicated by
`(user_id, group_id)`, sorted by `(user.email, group.name)`.

**`UserResourceBinding` rows are not shown** — they are internal auto-bindings (creator
gets Admin on resource creation). All user-visible access goes through group memberships.

#### Access Groups Modal

Accessible from the **Actions dropdown** (Admin only). Opens a Bootstrap modal
(`#accessGroupsModal`) containing the HTMX collaborators partial (`partials/entity-collaborators.html`):

- Lists current `GroupResourceBinding`s with a per-group revoke button.
- Group selector to add a new binding from the requesting user's own groups.
- Add/revoke POST to `entity_access_group_add` / `entity_access_group_revoke`.
- Partial re-renders in-place via HTMX (`hx-target`, `hx-swap="outerHTML"`).
- On modal close, if any HTMX request completed (`htmx:afterRequest` sets
  `modal.dataset.changed = 'true'`), the page reloads to reflect updated data.

#### Project Runs

Project runs are listed on `ProjectRunListView` (see §5). The overview queries no project
runs data. `descendants_by_kind` context is built for Admin users (delete confirmation modal).

#### Authorization

- `LoginRequiredMixin` enforces authentication.
- Non-superusers with no binding at level ≥ 1 receive `PermissionDenied` (HTTP 403).
- `is_admin` context flag: `user_has_role_on_object(user, entity, min_level=4)`.

---

### 4. Project Left Sidebar

**Template:** `pipes/family/templates/project/project-left-sidebar.html`

The project left sidebar is a static template included in all project sub-pages. It renders
three sections — **Project**, **Modeling**, and **Data** — each as a Bootstrap nav-pills list.

Active state is set via `request.resolver_match.url_name` comparison in the template — no context variable needed from the view. Working links resolve via `entity.pk` from view context; unimplemented items point to `#`.

The sidebar groups are:

| Section | Items | Status |
|---------|-------|--------|
| Project | Overview | ✅ `project_overview` |
| Project | Project Runs | ✅ `project_run_list` (active on `project_run_list` and `project_run_detail`) |
| Project | Pipeline | ✅ `entity_pipeline` |
| Project | Timeline | ✅ `entity_timeline` |
| Modeling | Teams | ✅ `project_team_list` |
| Modeling | Models | ✅ `project_model_list` (active on `project_model_list` and `project_model_detail`) |
| Modeling | Model Runs | `#` placeholder |
| Data | Datasets | `#` placeholder |
| Data | Tasks | `#` placeholder |
| Settings | Access Groups | ✅ `project_access_group_list` |
| Settings | Access Roles | ✅ `project_access_role_list` |

No `nav_items` context variable is passed from any view — the sidebar is self-contained.

---

### 5. Additional Views

**Pipeline:** `GET /project/<pk>/pipeline/` — `pipes.family.views.project.ProjectPipelineView`, template
`project/project-pipeline.html`, URL name `entity_pipeline`. Renders the project's DAG pipeline diagram.

**Timeline:** `GET /project/<pk>/timeline/` — `pipes.family.views.project.ProjectTimelineView`, template
`project/project-timeline.html`, URL name `entity_timeline`. Renders a Frappe Gantt chart (vendored at
`static/vendor/gantt/`) with four entity kinds as bars: Project (blue `#0079C2`), Project Milestone
(orange `#EE9521`, diamond style), Project Run (green `#7DA544`), Model (bright blue `#00A3E4`). Milestones
appear between the project bar and project run bars. Dependency arrows connect project→milestones and
runs→models. View mode buttons (Week / Month / Year). Below the chart: a full schedule table with columns
Kind, Name, Start, End, Description covering all entity kinds; past rows at 50% opacity. Data queries:
project meta, runs via `label='runs'`, models via `label='requires'` — three bulk queries. All bars use
`progress: 0` (progress tracking is a future feature). RBAC: Viewer (min_level=1). Frappe Gantt library
vendored at `static/vendor/gantt/frappe-gantt.umd.js` and `frappe-gantt.css`.

**Milestone List:** `GET /myspace/milestones/` — `pipes.family.views.project.ProjectMilestoneListView`, template
`project/project-milestone-list.html`, URL name `project_milestone_list`. Lists all milestones across
projects the user has access to, split into upcoming and completed.

**Project Run List:** `GET /project/<pk>/runs/` — `pipes.family.views.project.ProjectRunListView`,
template `project/project-run-list.html`, URL name `project_run_list`. Lists all project runs
linked via `EntityRelationship(source=project, label='runs')`. Table columns: Name (links to
`project_run_detail`), Description, Models (count), Start, End, View button. Model counts computed
in a single bulk `annotate` query — no N+1. RBAC: Viewer (min_level=1).

**Project Run Detail:** `GET /project/<project_pk>/runs/<run_pk>/` — `pipes.family.views.project.ProjectRunDetailView`,
URL name `project_run_detail`. ReactFlow diagram viewer showing model nodes and handoff edges for
the run. See ADR 0010 for full specification.

**Team List:** `GET /project/<pk>/teams/` — `pipes.family.views.project.ProjectTeamListView`,
template `project/project-team-list.html`, URL name `project_team_list`. Lists all teams owned
by the project (via `downstream(project).filter(kind='team')`). Table columns: Name (links to
team detail), # Members, Description, Affiliated Models (links to model detail). RBAC: Viewer (min_level=1).

**Team Detail:** `GET /project/<project_pk>/teams/<team_pk>/` — `pipes.family.views.project.ProjectTeamDetailView`,
template `project/project-team-detail.html`, URL name `project_team_detail`. Shows full team
detail: members table and affiliated models list (linked to `project_model_detail`).
Security: team is scoped to the project via `downstream(project).filter(kind='team')` — 404 if
team PK is not under the given project. RBAC: Viewer (min_level=1) on the project.

**Model List:** `GET /project/<pk>/models/` — `pipes.family.views.project.ProjectModelListView`,
template `project/project-model-list.html`, URL name `project_model_list`. Lists all models
under the project (via `downstream(project).filter(kind='model')`). Table columns: Name (links to
model detail), Type, Project Run (links to `project_run_detail`), Description, Schedule.
RBAC: Viewer (min_level=1).

**Model Detail:** `GET /project/<project_pk>/models/<model_pk>/` — `pipes.family.views.project.ProjectModelDetailView`,
template `project/project-model-detail.html`, URL name `project_model_detail`. Shows all
`ModelSchemaV1` fields plus Modeling Team (linked to team detail if affiliated team exists) and
Affiliated Team section. Security: model scoped via `downstream(project).filter(kind='model')`.
RBAC: Viewer (min_level=1) on the project.

**Project Access Groups:** `GET /project/<pk>/groups/` — `ProjectAccessGroupListView`, URL name `project_access_group_list`. Lists all `GroupResourceBinding`s for the project with their full member lists (bulk-fetched). Table: Group (rowspan) | Member email | Name | Role badge. RBAC: Viewer (min_level=1).

**Project Access Roles:** `GET /project/<pk>/roles/` — `ProjectAccessRoleListView`, URL name `project_access_role_list`. Lists all users with access to the project — via `UserResourceBinding` (Direct) or `GroupResourceBinding` + `GroupMembership`. Table: User | Access Group | Role | Name. RBAC: Viewer (min_level=1).

**Project Delete:** `POST /project/<pk>/delete/` — `pipes.family.views.project.ProjectDeleteView`,
URL name `project_delete`. Admin only. Uses `downstream()` CTE to collect full subgraph,
bulk-deletes all `EntityRelationship` rows first (PROTECT constraint), then descendants
then root entity, all inside `transaction.atomic()`. The `pre_delete` signal on the project
entity writes a deletion note to all linked `ConfigRecord`s. Redirects to `project_list`.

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
- `ProjectDeleteView` deletes the full entity subgraph atomically. Deletion is blocked if
  any entity has a `CatalogEntry` (PROTECT on `EntityVersion`).
- After project deletion, linked `ConfigRecord`s have their `note` field set and the
  "Go to Project" button on the config page is hidden (entity no longer exists).
- The `Owner` column on the listing page reads `metadata['owner']` (a `PersonSchema` JSON
  blob). No join is needed — the value is denormalized in the `metadata` JSONField.
