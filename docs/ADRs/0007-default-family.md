# ADR 0007 — Default Family

**Date:** 2026-06-04
**Updated:** 2026-06-09, 2026-06-11, 2026-06-16, 2026-06-17, 2026-06-24, 2026-07-02, 2026-07-29, 2026-10-07, 2026-11-06, 2026-11-30, 2026-12-01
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

The `default` family is defined in `pipes/family/registry.json` and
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

**URL:** `GET /myproject/projects/`
**View:** `pipes.project.views.ProjectListView`
**Template:** `pipes/project/templates/project-list.html`
**URL name:** `project_list`

The view is scoped to `family='default'` and `kind='project'` via `kwargs` in the URL
configuration. Left sidebar: `myproject-left-sidebar.html`.

#### Layout

Standard three-column layout from `base.html`. Breadcrumb: `MyProject / Projects`.
Left sidebar: `myproject-left-sidebar.html`.

Main content:

- Page header with title (`My <kind>s`) and one action button:
  - **Create via Config** — blue (`#0079C2`), links to `config_record_create`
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

- **Config** (`fa-eye` + "Config") — shown only when the project has an associated `ConfigRecord`. Links to `myproject_config_record_create?id=<pk>` (the config record viewer). Resolved via a bulk `ConfigRecord` query in `get_context_data`, annotated as `entity.latest_config` (most recently created config for that entity, or `None`).
- **Pipeline** (`fa-eye` + "Pipeline") — always shown. Links to `entity_pipeline`.

Both links use blue `#0079C2` with underline decoration.

#### Search

`?q=` filters case-insensitively across `Entity.name` and the entire `versions__metadata` JSONField cast to text (`Q(name__icontains=q) | Q(versions__metadata__icontains=q)`, `.distinct()`). This matches any field in the metadata blob — name, title, description, owner, assumptions, scenarios, etc.

---

### 3. Project Overview Page

**URL:** `GET /project/<pk>/overview/`
**View:** `pipes.project.views.ProjectOverviewView`
**Template:** `pipes/project/templates/project-overview.html`
**URL name:** `project_overview`

#### Breadcrumb

```
MyProject / <kind plural> / Project[<id>]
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
- **Actions dropdown** (top-right, Editor+ only — `{% if is_editor %}`) — `btn-outline-secondary` with blue gear icon,
  contains two sections:
  - **Project** — Update [Project] (links to `project_update`, ADR 0030; uses `kind_labels_singular.project`)
  - **Danger Zone** — Delete [Project] (Admin only; opens delete confirmation modal; uses `kind_labels_singular.project`)

**Left column (`col-lg-8`) — Entity Information table:**

A single `table-bordered` table (`.proj-info-table` from `myproject.css`) with a fixed
`220px` first column. Section header rows use `table-light` background. Sections rendered
when non-empty: Description, Owner, Schedule, Milestones, Assumptions, Requirements,
Scenarios, Sensitivities.

**Right column (`col-lg-4`) — cards (top to bottom):**

| Card | Content |
|------|---------|
| Collaborators | User / Role / Group table — shows only group-membership rows (not `UserResourceBinding` auto-bindings). Card header has an **"Access" button** (Admin only) that opens the access groups modal directly. |
| Record Log | One block per source config record (name linked only for a user with a role on it, format, status badge, ingesting user and time), then Created by/at from the entity and Updated by/at from the current version (`EntityVersion.updated_by`/`updated_at`). Built by `pipes/project/helpers/record_log.py:build_project_record_log` and rendered by `partials/project-record-log.html`. |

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

Accessible from the **"Access" button in the Collaborators card header** (Admin only). Opens a Bootstrap modal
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
- `is_admin` context flag (from `collaborators_context`): `is_superuser or user_has_role_on_object(user, entity, min_level=4)`.
- `is_editor` context flag: `is_superuser or user_has_role_on_object(user, entity, min_level=3)` — gates the Actions dropdown.

---

### 4. Project Left Sidebar

**Template:** `pipes/project/templates/project-left-sidebar.html`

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
| Modeling | Model Runs | disabled (no sidebar link — model runs are accessed from model detail page) |
| Data | Datasets | ✅ `project_dataset_list` (active on `project_dataset_list` and `project_dataset_detail`) |
| Data | Tasks | `#` placeholder |
| Settings | Access Groups | ✅ `project_access_group_list` |
| Settings | Access Roles | ✅ `project_access_role_list` |

No `nav_items` context variable is passed from any view — the sidebar is self-contained.

---

### 5. Additional Views

**Pipeline:** `GET /project/<pk>/pipeline/` — `pipes.project.views.ProjectPipelineView`, template
`project/project-pipeline.html`, URL name `entity_pipeline`. Renders the project's DAG pipeline diagram.

**Timeline:** `GET /project/<pk>/timeline/` — `pipes.project.views.ProjectTimelineView`, template
`project/project-timeline.html`, URL name `entity_timeline`. Renders a Frappe Gantt chart (vendored at
`static/vendor/gantt/`) with four entity kinds as bars: Project (blue `#0079C2`), Project Milestone
(orange `#EE9521`, diamond style), Project Run (green `#7DA544`), Model (bright blue `#00A3E4`). Milestones
appear between the project bar and project run bars. Dependency arrows connect project→milestones and
runs→models. View mode buttons (Week / Month / Year). Below the chart: a full schedule table with columns
Kind, Name, Start, End, Description covering all entity kinds; past rows at 50% opacity. Data queries:
project meta, runs via `label='runs'`, models via `label='requires'` — three bulk queries. All bars use
`progress: 0` (progress tracking is a future feature). RBAC: Viewer (min_level=1). Frappe Gantt library
vendored at `static/vendor/gantt/frappe-gantt.umd.js` and `frappe-gantt.css`.

**Milestone List:** `GET /myproject/milestones/` — `pipes.project.views.ProjectMilestoneListView`, template
`project/project-milestone-list.html`, URL name `project_milestone_list`. Lists all milestones across
projects the user has access to, split into upcoming and completed.

**Project Run List:** `GET /project/<pk>/runs/` — `pipes.project.views.ProjectRunListView`,
template `project/project-run-list.html`, URL name `project_run_list`. Lists all project runs
linked via `EntityRelationship(source=project, label='runs')`. Table columns: Name (links to
`project_run_detail`), Description, Models (count), Start, End, View button. Model counts computed
in a single bulk `annotate` query — no N+1. Header "+ [Run]" dropdown (blue, `kind_labels_singular.project_run`; contains "From Config", which links to config
create anchored to the project with `kind=project_run`, and "From Diagram", a disabled item marked "(coming soon)")
visible only to Editor+ (`is_editor`, min_level=3). RBAC: Viewer (min_level=1).

**Project Run Detail:** `GET /project/<project_pk>/runs/<run_pk>/` — `pipes.project.views.ProjectRunDetailView`,
URL name `project_run_detail`. ReactFlow diagram viewer showing model nodes and handoff edges for
the run. See ADR 0010 for full specification. Page header shows the run name and action controls:
"+ [Models]" dropdown (Contributor+, `is_contributor`, min_level=2) and an "Actions" dropdown shown to
Editor+ (`is_editor`, min_level=3 on the project) with a **Project** section (Update [Run], linking to
`project_run_update`, ADR 0030) and, for Admin only (`is_admin`), a **Danger Zone** section with
Delete [Run]. Delete confirmation modal lists all downstream
entities grouped by kind (fetched via `downstream(run)` and passed as `downstream_by_kind`). Modal
rendered only when `is_admin` is true.

**Project Run Delete:** `POST /project/<pk>/runs/<run_pk>/delete/` — `pipes.project.views.ProjectRunDeleteView`,
URL name `project_run_delete`. Admin (min_level=5) on project. Uses `downstream(run)` CTE to collect
all descendants (models, model_runs, etc.), bulk-deletes all `EntityRelationship` rows then entity
rows in `transaction.atomic()`. Redirects to `project_run_list`.

**Team List:** `GET /project/<pk>/teams/` — `pipes.project.views.ProjectTeamListView`,
template `project/project-team-list.html`, URL name `project_team_list`. Lists all teams owned
by the project (via `downstream(project).filter(kind='team')`). Table columns: Name (links to
team detail), # Members, Description, Affiliated Models (links to model detail). RBAC: Viewer (min_level=1).
Editors and above see a "New Team" button linking to `project_team_create` (ADR 0032).

**Team Create / Update / Delete:** `project_team_create` (`project/<pk>/teams/new/`, Editor),
`project_team_update` (`project/<project_pk>/teams/<team_pk>/update/`, Editor) and `project_team_delete`
(`project/<project_pk>/teams/<team_pk>/delete/`, POST, Admin) are defined in ADR 0032. A team name is required and
unique within its project (case-insensitive, trimmed).

**Team Detail:** `GET /project/<project_pk>/teams/<team_pk>/` — `pipes.project.views.ProjectTeamDetailView`,
template `project/project-team-detail.html`, URL name `project_team_detail`. Shows full team
detail: members table and affiliated models list (linked to `project_model_detail`). Editors
and above see an **Actions** dropdown with **Edit** (`project_team_update`); Admins also see a Danger Zone
**Delete** that opens a centered modal (ADR 0032 §6): with members it reads "Remove all members before deleting the
team attached to the project." and offers only Close; without members it names the team, lists the affiliated
models that lose the link, and POSTs to `project_team_delete`.
Security: team is scoped to the project via `downstream(project).filter(kind='team')` — 404 if
team PK is not under the given project. RBAC: Viewer (min_level=1) on the project.

**Model List:** `GET /project/<pk>/models/` — `pipes.project.views.ProjectModelListView`,
template `project/project-model-list.html`, URL name `project_model_list`. Lists all models
under the project (via `downstream(project).filter(kind='model')`). Table columns: Name (links to
model detail), Type, #Model Runs (bulk count via `performs` aggregation), Project Run (links to `project_run_detail`), Schedule, Created.
RBAC: Viewer (min_level=1).

**Model Detail:** `GET /project/<project_pk>/models/<model_pk>/` — `pipes.project.views.ProjectModelDetailView`,
template `project-model-detail.html`, URL name `project_model_detail`. Shows every
`ModelSchema` field through the shared display component (`pipes/domain/helpers/entity_view.py`,
`partials/entity-view-sections.html`; ADR 0033 §3): an Overview table of the scalar fields and collapsible sections for
assumptions, requirements, expected scenarios, scenario mappings and `other`, with nothing truncated. Below it, the
Affiliated Team section (the team linked by `affiliated`). Security: model scoped via
`downstream(project).filter(kind='model')`.
RBAC: Viewer (min_level=1) on the project. Header: "+ [Model Run]" dropdown (Contributor+, `is_contributor`)
and an "Actions" dropdown shown to Editor+ (`is_editor`, min_level=3 on the project) with **Edit [Model]** (linking to
`project_model_update`, ADR 0033) and, for Admin only (`is_admin`), a **Danger Zone** with Delete [Model], which opens a
centered modal. The modal is rendered only when `is_admin` is true. The view sets `is_contributor`, `is_editor` and
`is_admin`.

**Model Update:** `project_model_update`, `project/<project_pk>/models/<model_pk>/update/`,
`pipes.project.views.ProjectModelUpdateView` (Editor, ADR 0033): the shared entity update flow for a model. Changing
`modeling_team` re-points the model's `affiliated` team link in the same transaction (ADR 0033 §5). A model is not
created in the UI; it arrives through config intake.
The model detail page also shows an inline model runs table (name/version/description, linked to
model run detail) fetched via direct `performs` relationships (not `downstream()`, to avoid
showing runs from sibling models). `ProjectModelListView` includes a `#model_run` count column
fetched in bulk via `EntityRelationship.objects.filter(label='performs')` aggregation.

All project/run/team/model listing tables include a leading "Kind" column using
`kind_labels_singular` for family-aware display (e.g. "Run" / "Scenario" for ifac).

**Entity relationship hierarchy:**
```
project  →(runs)→  project_run  →(requires)→  model  →(performs)→  model_run  →(produced)→  dataset  →(used)→  task
```

**Model Run Detail:** `GET /project/<project_pk>/models/<model_pk>/runs/<run_pk>/` also shows
an inline datasets table (Kind/Name/Version/Format/Description) fetched via direct `produced`
relationships (`run.outgoing_relationships.filter(label='produced')`). Header has "+ [Dataset]"
dropdown (Contributor+, `is_contributor`) and the Actions dropdown described under Model Run Detail below.
`DatasetValidator` wraps `DatasetSchema`; `DefaultValidator` dispatches on
`kind='dataset'` requiring `context['model_run']`; dataset entities linked via `produced`.

**Model Run Detail:** `GET /project/<project_pk>/models/<model_pk>/runs/<run_pk>/` — `pipes.project.views.ProjectModelRunDetailView`,
URL name `project_model_run_detail`. Shows every `ModelRunSchema` field (name, description, version,
notes, assumptions, source_code, config, env_deps) through the shared display component
(`pipes/domain/helpers/entity_view.py`, `partials/entity-view-sections.html`; ADR 0033 §3, ADR 0034 §3), nothing
truncated, above the datasets table. Header: Actions dropdown shown to Editor+ (`is_editor`, min_level=3 on the project)
with **Edit [Model Run]** (linking to `project_model_run_update`, ADR 0034) and, for Admin only (`is_admin`), a
**Danger Zone** with Delete [Model Run], which opens a centered modal rendered only when `is_admin` is true. The view
sets `is_contributor`, `is_editor` and `is_admin`. Run scoped via direct `performs` relationship
(`model.outgoing_relationships.filter(label='performs')`), not `downstream()`. RBAC: Viewer (min_level=1) on project.

**Model Run Update:** `project_model_run_update`, `project/<project_pk>/model-runs/<model_run_pk>/update/`,
`pipes.project.views.ProjectModelRunUpdateView` (Editor, ADR 0034): the shared entity update flow for a model run,
returning to `project_model_run_detail` of the model that `performs` it. A model run is not created in the UI; it
arrives through config intake.

**Model Run Delete:** `POST /project/<project_pk>/models/<model_pk>/runs/<run_pk>/delete/` —
`pipes.project.views.ProjectModelRunDeleteView`, URL name `project_model_run_delete`. Admin
(min_level=5) on project. Deletes model_run + descendants via `downstream(run)` CTE.
Redirects to `project_model_detail`.

**Model Delete:** `POST /project/<project_pk>/models/<model_pk>/delete/` — `pipes.project.views.ProjectModelDeleteView`,
URL name `project_model_delete`. Admin only (min_level=5 on project). Uses `downstream(model)` CTE
to collect full subgraph (model_runs, datasets, etc.), bulk-deletes all `EntityRelationship` rows
then all descendant entities then the model itself inside `transaction.atomic()`. Redirects to
`project_model_list`. Triggered by confirmation modal on the model detail page.

**Dataset List:** `GET /project/<pk>/datasets/` — `pipes.project.views.ProjectDatasetListView`,
URL name `project_dataset_list`. Fetches project with `family=active_session_family` (404 if family mismatch), then lists datasets via `downstream(project).filter(kind='dataset')`. Resolves each dataset's ancestry (model_run, model, project_run) via four bulk queries (`produced`→`performs`→`requires`). Table: Kind/Name/Version/Format/ProjectRun/Model/ModelRun/Created. Name links to `project_dataset_detail` (requires all 5 ancestry PKs). Left sidebar Datasets item active on both list and detail URL names. RBAC: Viewer (min_level=1).

**Dataset Detail:** `GET /project/<project_pk>/runs/<run_pk>/models/<model_pk>/model-runs/<model_run_pk>/datasets/<ds_pk>/` — `pipes.project.views.ProjectDatasetDetailView`, URL name `project_dataset_detail`. Loads full ancestry chain from URL kwargs. Shows every `DatasetSchema` field (the scalar fields in the Overview; sections for the `registration_author`, `temporal_info`, `spatial_info` and `source_code` groups, the year, unit, scenario, sensitivity and link lists, and the `location` and `other` dictionaries) through the shared display component (`pipes/domain/helpers/entity_view.py`, `partials/entity-view-sections.html`; ADR 0033 §3, ADR 0035 §3), nothing truncated, plus a context table linking back to project_run/model/model_run. Header has a "+ Tasks" dropdown (Contributor+, `is_contributor`) and an Actions dropdown shown to Editor+ (`is_editor`, min_level=3 on the project) with **Edit [Dataset]** (linking to `project_dataset_update`, ADR 0035) and, for Admin only (`is_admin`), a **Danger Zone** with Delete [Dataset] that opens a centered modal. Inline tasks table at the bottom shows tasks linked via `dataset --used--> task` (Name/Label/Status/Created, links to `project_task_detail`). RBAC: Viewer (min_level=1); `is_contributor` = min_level=2, `is_editor` = min_level=3, `is_admin` = min_level=5 on project.

**Dataset Update:** `project_dataset_update`, `project/<project_pk>/datasets/<dataset_pk>/update/`, `pipes.project.views.ProjectDatasetUpdateView` (Editor, ADR 0035): the shared entity update flow for a dataset, resolved through `downstream(project).filter(kind='dataset')`. It returns to `project_dataset_detail` with the producing model run (`produced` edge), its model (`performs` edge) and the lowest-pk project run that `requires` that model; a dataset with a missing link is a 404. A dataset is not created in the UI; it arrives through config intake.

**Dataset entity family:** Dataset entities are created with `family=anchor_model_run.family` (not the config record's family) to ensure the dataset inherits the same family as its parent entities, keeping family-scoped queries consistent.

**Dataset Delete:** `POST /project/<project_pk>/runs/<run_pk>/models/<model_pk>/model-runs/<model_run_pk>/datasets/<ds_pk>/delete/` — `pipes.project.views.ProjectDatasetDeleteView`, URL name `project_dataset_delete`. Admin (min_level=5) on project. Cascades via `downstream(dataset)`. Redirects to `project_dataset_list`.

**Task List:** `GET /project/<pk>/tasks/` — `pipes.project.views.ProjectTaskListView`, URL name `project_task_list`. Fetches project with `family=active_session_family` (404 if family mismatch), then lists tasks via `downstream(project).filter(kind='task')`. Resolves each task's ancestry (dataset, model_run, model, project_run) via five bulk queries (`used`→`produced`→`performs`→`requires`). Table: Kind/Name/Label/Status/Dataset/ModelRun/Model/ProjectRun/Created. Status rendered as colored badge (SUCCESS=green, RUNNING=blue, PENDING=yellow, FAILURE=red). Left sidebar Tasks item active on both list and detail URL names. RBAC: Viewer (min_level=1).

**Task Detail:** `GET /project/<project_pk>/tasks/<task_pk>/` — `pipes.project.views.ProjectTaskDetailView`, URL name `project_task_detail`. Short 2-pk URL — ancestry (dataset, model_run, model, project_run) resolved at query time by walking up the `used`/`produced`/`performs`/`requires` chain. IDOR guard: task verified via `downstream(project).filter(kind='task')`. Shows every `TaskSchema` field through the shared display component (`pipes/domain/helpers/entity_view.py`, `partials/entity-view-sections.html`; ADR 0033 §3, ADR 0036 §4): the scalar fields (name, label, status, description, the scheduled and completion dates, logs, notes) in the Overview, sections for the `assignee` and `source_code` groups, the `steps` table, the input/output dataset names and the input parameters and output values dictionaries, nothing truncated. The header keeps the coloured status badge. Context table links to dataset/model_run/model/project_run detail pages. Actions dropdown shown to Editor+ (`is_editor`, min_level=3 on the project) with **Edit [Task]** (linking to `project_task_update`, ADR 0036) and a **Danger Zone** with Delete [Task] that opens a centered modal. RBAC: Viewer (min_level=1); `is_editor` = min_level=3 on project.

**Task Update:** `project_task_update`, `project/<project_pk>/tasks/<task_pk>/update/`, `pipes.project.views.ProjectTaskUpdateView` (Editor, ADR 0036): the shared entity update flow for a task, resolved through `downstream(project).filter(kind='task')`. It returns to `project_task_detail` with `(project_pk, task_pk)`. The `status` field is a `select` of the four `ExecutionStatus` values. A task is not created in the UI; it arrives through config intake.

**Task Delete:** `POST /project/<project_pk>/tasks/<task_pk>/delete/` — `pipes.project.views.ProjectTaskDeleteView`, URL name `project_task_delete`. Editor+ (min_level=3) on project — intentionally more permissive than other entity deletes (Admin/4) since tasks are leaf-node workflow metadata. IDOR guard via `downstream(project)`. Tasks are leaf nodes: deletes entity + `Q(source=task)|Q(target=task)` relationships only, no `downstream()` walk needed. Redirects to `project_task_list`.

**Task config intake:** `TaskValidator` wraps `TaskSchema` via `BaseValidator`. `DefaultValidator` dispatches on `kind='task'` requiring `context['dataset']`. Config submit path creates task entities linked to the anchor dataset via `dataset --used--> task`. Config create/update ancestry walk uses `('used', 'dataset')` for task→dataset parent lookup.

**Project Access Groups:** `GET /project/<pk>/groups/` — `ProjectAccessGroupListView`, URL name `project_access_group_list`. Lists all `GroupResourceBinding`s for the project with their full member lists (bulk-fetched). Table: Group (rowspan) | Member email | Name | Role badge. RBAC: Viewer (min_level=1).

**Project Access Roles:** `GET /project/<pk>/roles/` — `ProjectAccessRoleListView`, URL name `project_access_role_list`. Lists all users with access to the project — via `UserResourceBinding` (Direct) or `GroupResourceBinding` + `GroupMembership`. Table: User | Access Group | Role | Name. RBAC: Viewer (min_level=1).

**Project Delete:** `POST /project/<pk>/delete/` — `pipes.project.views.ProjectDeleteView`,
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
