# ADR 0005 — Project App

**Date:** 2026-05-18
**Status:** Accepted

---

## Context

The `project` Django app is the core domain entity in PIPES. A `Project` is the top-level
container for all modeling work: phases, models, model runs, datasets, handoffs, and
co-simulations all live beneath it. Projects can be created three ways:

1. **Config intake** — submitting a TOML/JSON/YAML config file via the `configloader` app (ADR 0004)
2. **Diagram intake** — submitting a ReactFlow diagram via the `diagrambuilder` app (ADR 0004)

This ADR defines the ingestion flow that follows config/diagram submission, the project
listing page design, and the project overview page design. Manual creation, update, and delete
behavior will be added in subsequent revisions.

---

## Decision

### 1. Post-Submission Ingestion Flow

When a user submits a `ConfigRecord` (via `POST /api/configloader/submit/`), the following
sequence executes inside a single database transaction (per ADR 0004, Section 3):

1. Parse the raw config content (TOML/JSON/YAML).
2. Run `ConfigValidator` against the parsed payload.
3. On validation success:
   a. Create the `Project` record (and any downstream resources — Phase, Model, Dataset, etc. —
      declared in the config).
   b. Save the `ConfigRecord` as `SUBMITTED`.
   c. Create an `IntakeRecord` linking `ConfigRecord → Project` (and any other target resources).
   d. Auto-create a `UserResourceBinding` granting the submitting user the `Admin` role on the
      new `Project`.
   e. Propagate all `GroupResourceBinding`s from the `ConfigRecord` to the new `Project`. For
      every `GroupResourceBinding` on the `ConfigRecord`, create a corresponding
      `GroupResourceBinding` on the `Project` referencing the same `AccessGroup`. Members of
      those groups inherit access to the project immediately via their existing `GroupMembership`
      roles — no additional `GroupMembership` records are created.
4. Redirect (web) or return `201` (API) with the new project's URL at `/project/<pk>/overview/`.

No partial state is left in the database on failure — the transaction rolls back entirely.

`GroupResourceBinding` propagation (step 3e) applies to config intake only in this iteration.
`DiagramRecord` submission creates the `Project` and `IntakeRecord` (steps 3a–3d) but does not
propagate group bindings — that is deferred to a future revision.


### 2. Project Listing Page

**URL:** `GET /workspace/projects/`

#### Layout

The page uses the standard three-column layout from `base.html`. The main content area
contains:

- A **page header** with the page title ("Projects") and two action buttons aligned to the
  right:
  - **Create via Config** — navigates to the config record create page
  - **Create via Diagram** — navigates to the diagram record create page

- A **search box** directly above the table, a plain text input that submits via `?q=` and
  filters server-side. Hidden when there are no projects and no active query. When no projects
  exist, the empty state renders two equivalent creation buttons in place of the table.

- A **projects table** with the following columns:

  | Column | Source | Notes |
  |--------|--------|-------|
  | Name | `Project.metadata['name']` | Links to `/project/<pk>/overview/` |
  | Title | `Project.metadata['title']` | Displayed as muted text; `—` if absent |
  | Owner | `Project.metadata['owner']` | `PersonSchema` — display as `first_name last_name` |
  | Created | `Project.created_at` | Formatted as `YYYY-MM-DD` |
  | Access Groups | `AccessGroup`s bound to the project via `GroupResourceBinding` | Linked group names; `—` if none |

- **Pagination** at 50 rows per page using Django's `Paginator`. Page controls appear below
  the table.

#### Access Filtering

The listing query returns only projects the requesting user has at least `Viewer` access to,
following the effective role resolution rules in ADR 0003:

- Direct `UserResourceBinding` on the `Project`
- `GroupMembership` role for any `AccessGroup` bound to the `Project` via `GroupResourceBinding`

Superusers see all projects.

#### Search

The `?q=` query parameter filters across three JSONField lookups (all case-insensitive, OR'd):

- `metadata__name__icontains`
- `metadata__title__icontains`
- `metadata__owner__first_name__icontains`
- `metadata__owner__last_name__icontains`

Search and pagination compose: `?q=solar&page=2` returns page 2 of the filtered result set.
The search box is hidden when there are no projects and no active query.

#### Action Buttons

| Button | Style | Destination |
|--------|-------|-------------|
| Create via Config | Blue (`#0079C2`) | `/workspace/config/create/` |
| Create via Diagram | Outline secondary | `/workspace/diagrams/create/` |

Button sizing follows the CLAUDE.md rule: default Bootstrap `btn` size (no `btn-sm`) for all
header action buttons.

### 3. Project Overview Page

**URL:** `GET /project/<pk>/overview/`

#### Breadcrumb

```
Workspace / Projects / Project(<project name>)
```

All three segments are links. The final segment renders as the literal text
`Project(<project name>)`, links to the current overview page, and is marked
`aria-current="page"`.

#### Left Sidebar

The project left sidebar lists **Overview** as the first nav item (above Pipeline), linking to
`/project/<pk>/overview/` with `fa-house` icon. The active state highlights when
`url_name == 'project_overview'`.

Sidebar section order: Overview · Pipeline · Phases · Timeline | (Modeling) | (Data) | Settings.

#### Layout

The page uses the standard three-column layout. The main content area is a two-column grid
(`col-lg-8` / `col-lg-4`).

**Page header** (full width, above the grid):
- Project `name` as `h4 fw-semibold` with status badges rendered inline in the heading:
  - Active/Inactive badge: green (`#7DA544`) or dark gray (`#626D72`)
  - Public/Private badge: blue (`#0079C2`) or dark gray (`#626D72`)
- `metadata.title` as muted subtitle beneath the heading if present.
- No action buttons in the header. Access management is accessed through the Collaborators card.

**Left column (`col-lg-8`) — Project Information card:**

A single `table-bordered` table with a fixed `220px` first column (via `<colgroup>`) so all
value cells start at the same horizontal position. Section header rows (Description, Owner,
Schedule, Milestones, Assumptions, Requirements, Scenarios, Sensitivities) use `table-light`
background, increased height (`4rem`), and `vertical-align: bottom` to anchor the label at the
bottom of the cell. Data rows use `vertical-align: middle`. All cells share a uniform
`font-size: 0.875rem` and consistent `border-color: #dee2e6`.

Sections present in the table (each omitted if the corresponding metadata field is empty/blank):

| Section | Content |
|---------|---------|
| Description | `metadata.description` spanning both columns |
| Owner | Name row: `metadata.owner.first_name last_name`; Email row: `metadata.owner.email` |
| Schedule | Start Date: `metadata.scheduled_start` formatted `F j, Y`; End Date: `metadata.scheduled_end` formatted `F j, Y` |
| Milestones | One row per milestone: col 1 = name; col 2 = due date (muted, small) stacked above description |
| Assumptions | One row per assumption: col 1 = name; col 2 = description |
| Requirements | One row per requirement: col 1 = name; col 2 = value |
| Scenarios | One row per scenario: col 1 = name; col 2 = description; icon: `fa-code-branch` |
| Sensitivities | One row per sensitivity: col 1 = name; col 2 = description |

Table styles live in `pipes/project/static/css/project.css` (class `.proj-info-table`) and
are loaded via `{% static 'css/project.css' %}` in the `extra_styles` block.

**Right column (`col-lg-4`) — Creator & Collaborators:**

| Card | Content |
|------|---------|
| Creator | `project.created_by.get_full_name` (or email); `project.created_at` formatted `Y-m-d`; `project.updated_at` formatted `Y-m-d` |
| Collaborators | Table: Email / Full Name / Group / Role for all users with access (via `UserResourceBinding` and `GroupMembership` on bound groups). Admin users see a **Manage** button (`btn-sm`, blue `#0079C2`) in the card header that opens the access groups modal. Non-admin users see the table read-only. |

#### Visibility Badges

`Project.is_active` and `Project.is_public` are `BooleanField`s on `Project`. Both are rendered
inline in the `<h4>` as small badges (`font-size: 0.65rem; vertical-align: middle`):

- `is_active = True` → **Active**, green (`#7DA544`); `False` → **Inactive**, dark gray (`#626D72`)
- `is_public = True` → **Public**, blue (`#0079C2`); `False` → **Private**, dark gray (`#626D72`)

Display-only in this iteration. Toggling via the UI is deferred.

#### Access Groups Management Modal

Admin users see a **Manage** button in the Collaborators card header. Clicking it opens a
Bootstrap modal (`#accessGroupsModal`) containing the HTMX-driven collaborators partial
(`partials/project-collaborators.html`):

- Lists current `GroupResourceBinding`s with member count and a per-group revoke button.
- Provides a group selector (`<select name="group_id">`) populated with the requesting user's
  own groups to add a new `GroupResourceBinding`. Any project Admin may bind any group — there
  is no secondary requirement that the admin also be a group-level admin.
- Add/revoke actions POST to `project_access_group_add` and `project_access_group_revoke`.
- The partial re-renders in-place via HTMX (`hx-target="#project-collaborators-panel-body"`,
  `hx-swap="outerHTML"`).
- On modal close (`hidden.bs.modal`), if any HTMX request completed during the session
  (`htmx:afterRequest` sets `modal.dataset.changed = 'true'`), the page reloads to reflect
  updated collaborator data. This replaces an earlier Alpine.js approach.

#### Authorization

- `LoginRequiredMixin` enforces authentication.
- Non-superusers with no binding (direct `UserResourceBinding` or via any `GroupResourceBinding`)
  at level ≥ 1 receive `PermissionDenied` (HTTP 403).
- Superusers bypass the binding check and always have access.
- The `is_admin` context variable is `True` when `user_has_role_on_object(user, project, min_level=4)`.

#### Context Population (`_collaborators_context`)

To avoid N+1 queries, collaborator rows are built in two bulk queries:

1. Fetch all `GroupResourceBinding`s for the project in one query.
2. Fetch all `GroupMembership`s for the bound group IDs in one query, bucketed into a dict by `group_id`.

The resulting `collaborator_rows` list contains dicts with keys `user`, `role`, `group`
(group is `None` for direct `UserResourceBinding` rows). Rows are deduplicated by
`(user_id, group_id)` and sorted by `(user.email, group.name)`.

---

## Consequences

- The project listing view at `/workspace/projects/` must apply the RBAC filter described
  above — a plain `Project.objects.all()` query is not permitted.
- The `Owner` column reads `Project.metadata['owner']` (a `PersonSchema` JSON blob with
  `first_name`, `last_name`, `email`, `organization`). No join is needed — the value is
  already denormalized in the `metadata` JSONField. Display as `first_name last_name`.
- The Access Groups column is resolved in `get_context_data` via a single bulk
  `GroupResourceBinding` query for all projects on the current page, then attached as
  `project.access_groups` on each object. This avoids N+1 queries. Each group renders as a
  link to its detail page.
- The project name links to `/project/<pk>/overview/` using a path parameter (`<int:pk>`),
  not a query string.
- Pagination at 50 rows is the default and is not user-configurable in this iteration.
- The project overview URL uses a path parameter (`/project/<int:pk>/overview/`), not a query
  string. All breadcrumbs and sidebar links across sub-pages pass `project.pk` as the URL arg.
- `Project.is_active` and `Project.is_public` are model-level `BooleanField`s. The overview
  page renders both as inline badges in the `<h4>` heading. Toggling either via the UI is deferred.
- The overview page's access management modal reuses the HTMX collaborators partial pattern
  from `configloader`. The modal entry point is a **Manage** button in the Collaborators card
  header (admin-only); there is no separate header-level Manage Access button.
- The project overview left column uses a single `table-bordered` table (`.proj-info-table`)
  with section header rows instead of separate Bootstrap cards. Table styles live in
  `pipes/project/static/css/project.css`.
- Create, update, and delete flows for `Project` are deferred to the next revision of this ADR.
