# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this monorepo.

---

## 1. Project Overview

PIPES (Pipeline for Integrated Projects in Energy Systems) is a Python application built for project management,
data/metadata management, and workflow management among integrated modeling teams.

Key Features
* User interface for pipeline visibility and project coordination / management
* Robust, multi-level, and multi-dimensional metadata management
* Model, tool, and storage agnostic
* Task management, automated validation, and quality control checkpoints
* Required transforms for dataset handoffs
* Event triggers and notifications
* Multi-interface for model integration and data/metadata management, including WEB, API, and CLI.

PIPES facilitates the management of data requirements, tasks, and progress tracking, serving as a higher-level
integration layer that works across various data and modeling software. This tool integrates models, data, and tools
to perform large-scale, integrated analysis work at scale. PIPES is designed to streamline integrated modeling projects,
enhance collaboration, and ensure the quality and efficiency of data management and workflow processes.

---

## 2. Project Structure

The project directory structure/layout is shown below:

```
pipes/
├── Dockerfile / Dockerfile.prod
├── docker-compose.yaml         # Services: postgres, django, webpack
├── entrypoint.sh               # Runs manage.py runserver with local settings
├── manage.py                   # Django entry point
├── pyproject.toml              # CLI package definition (hatchling)
├── requirements-dev.txt        # Dev-only dependencies (debug-toolbar, djlint)
├── requirements.txt            # Web app runtime dependencies
│
├── cli/                        # Standalone CLI tool
│   ├── auth.py                 # Token-based auth helpers
│   ├── main.py                 # Click commands: login, logout, get, status
│   └── settings.py             # Local credential storage
│
├── deployment/                 # Production deployment docs and config
│
├── pipes/                      # Django project package
│   ├── settings/
│   │   ├── base.py             # Shared settings
│   │   ├── local.py            # Development overrides (DEBUG=True, debug-toolbar)
│   │   └── prod.py             # Production overrides
│   ├── urls.py                 # Root URL configuration
│   │
│   ├── access/                 # RBAC: AccessGroup, GroupMembership, GroupResourceBinding; `sync_roles` command; access-left-sidebar.html
│   ├── accounts/               # User model, login/logout/register views, email backend, Cognito backend
│   ├── catalog/                # CatalogEntry model (is_public, catalog_version); CatalogView at /catalog/; catalog.css; catalog-left-sidebar.html
│   ├── config/                 # ConfigRecord model; TOML/JSON/YAML intake; state machine (DRAFT→VALIDATED→SUBMITTED)
│   │   ├── apis/               # REST: ConfigSubmitAPI, ConfigValidateAPI
│   │   ├── templatetags/       # config_tags.py — kind_label filter
│   │   ├── tests/              # APITestCase + fixture data (test-project.toml)
│   │   └── views/              # Web: ConfigRecordCreateView (create-only), ConfigRecordUpdateView (edit/validate/submit), ConfigRecordListView, access group views
│   ├── diagram/                # DiagramRecord model + ReactFlow editor view
│   │   ├── templates/          # diagram-create.html
│   │   └── views/              # DiagramRecordCreateView
│   ├── docs/                   # Wagtail CMS documentation pages (served at /docs/)
│   ├── domain/                 # Entity, EntityVersion, EntityRelationship models + domain DB layer
│   │   └── static/css/         # domain.css
│   ├── family/                 # Family + FamilyKind DB models; family contrib packages; SetFamilyView
│   │   ├── common/             # Shared base schemas and validators
│   │   ├── contrib/
│   │   │   ├── registry.json   # single registry listing ALL families as a JSON array
│   │   │   ├── default/        # PIPES built-in family: schemas/, validators/
│   │   │   └── ifac/           # IFAC contrib family: schemas/, validators/ (catalog_model label="Tool"/plural="Tools"; catalog_dataset label="Dataset")
│   │   ├── management/commands/  # sync_families
│   │   ├── templates/partials/ # partial templates
│   │   ├── tests/              # test_base_validator.py, test_context_processor.py, test_default_validator.py, test_set_family_view.py, test_sync_families.py
│   │   ├── views/              # SetFamilyView only
│   │   └── utils.py            # get_validator_class(family), get_kind_label(family, kind) — dynamic validator loading via Family.validator
│   ├── home/                   # Landing/home page
│   └── myspace/                # User personal dashboard; all project views, APIs, and templates
│       ├── apis/               # PipelineLoadAPI, PipelineSaveAPI, PipelineMetadataAPI, ProjectRunLoadAPI, ProjectRunSaveAPI
│       ├── static/css/         # myspace.css (includes .k-detail-table rules)
│       ├── templates/          # myspace.html, myspace-left-sidebar.html, myspace-right-sidebar.html, project-list.html, project-overview.html, project-pipeline.html, project-run-list.html, project-run-detail.html, project-timeline.html, project-milestone-list.html, project-team-list.html, project-team-detail.html, project-model-list.html, project-model-detail.html, project-model-run-detail.html, project-access-groups.html, project-access-roles.html, project-left-sidebar.html, project-dataset-list.html, project-dataset-detail.html, project-task-list.html, project-task-detail.html
│       ├── tests/              # test_project_list_view.py, test_project_overview_view.py, test_project_milestone_list_view.py, test_project_run_list_view.py, test_project_run_viewer.py, test_project_team_list_view.py, test_project_team_detail_view.py, test_project_model_list_view.py, test_project_model_detail_view.py, test_project_model_run_views.py, test_project_task_views.py, test_project_dataset_views.py, test_project_delete_view.py, test_entity_access_group_views.py, test_entity_pipeline_timeline_views.py, test_pipeline_api.py
│       └── views/              # MyspaceView, ProjectListView, ProjectOverviewView, ProjectPipelineView, ProjectRunListView, ProjectRunDetailView, ProjectRunDeleteView, ProjectTimelineView, ProjectMilestoneListView, ProjectTeamListView, ProjectTeamDetailView, ProjectModelListView, ProjectModelDetailView, ProjectModelRunDetailView, ProjectModelRunDeleteView, ProjectDatasetListView, ProjectDatasetDetailView, ProjectDatasetDeleteView, ProjectTaskListView, ProjectTaskDetailView, ProjectTaskDeleteView, ProjectAccessGroupListView, ProjectAccessRoleListView, ProjectDeleteView, ProjectModelDeleteView
│
├── reactflow/                  # React/Webpack frontend (diagram editor + pipeline viewers)
│   ├── src/
│   │   ├── editor.jsx                    # ReactFlow diagram editor entry point
│   │   ├── index.jsx                     # Secondary entry point
│   │   ├── common/                       # Shared components imported by both viewer bundles
│   │   │   ├── AttributePanel.jsx        # Handles node + edge selection; three states
│   │   │   ├── layout.js                 # ELK_OPTIONS, ARROW_MARKER, EDGE_DEFAULTS, applyElkLayout
│   │   │   └── nodes/                    # BaseNode.jsx + per-kind node components (all 8)
│   │   ├── project-pipeline/             # Project pipeline viewer bundle
│   │   │   ├── index.jsx                 # Exports window.initProjectPipelineViewer
│   │   │   └── ProjectPipelineViewer.jsx
│   │   └── project-run-pipeline/         # Project run pipeline viewer bundle
│   │       ├── index.jsx                 # Exports window.initProjectRunPipelineViewer
│   │       └── ProjectRunPipelineViewer.jsx
│   ├── package.json            # @xyflow/react, React 19, Webpack 5, elkjs
│   └── webpack.config.js       # Entry: reactflow, projectPipeline, projectRunPipeline
│
├── example-data/               # Sample configs by entity kind: projects/, project-runs/, models/, model-runs/
├── scripts/                    # Utility scripts (e.g. cleanup_migrations.py)
│
└── static/                     # Project-level static files
    ├── bundles/                # Webpack output (gitignored)
    ├── images/                 # Logos and branding
    └── vendor/                 # Vendored libraries (e.g. Font Awesome, Frappe Gantt)
```

All custom Django apps live under `pipes/` and are registered in `INSTALLED_APPS` as `pipes.<appname>`. Each app follows the standard layout: `models.py`, `views/`, `urls.py`, `templates/`, `migrations/`, and often `schemas/` (Pydantic) and `validator.py`.

**Settings hierarchy:** `pipes/settings/base.py` → `pipes/settings/local.py` (dev) / `pipes/settings/prod.py` (prod). The entrypoint uses `local` settings; always pass `--settings pipes.settings.local` when running management commands manually.

**Metadata pattern:** `EntityVersion.metadata` is a `JSONField` storing structured data validated against a Pydantic schema in `pipes/family/contrib/<family>/schemas/`. This keeps the DB schema flexible while enforcing structure in Python.

**Validators (`pipes/family/contrib/<family>/validators/`):** `DefaultValidator` is a standalone orchestrator that validates a full multi-kind config file (project, project_run, model, team) in hierarchy order, fail-fast, delegating to per-kind sub-validators (`ProjectValidator`, `ProjectRunValidator`, `ModelValidator`, `TeamValidator`) each extending `BaseValidator`. Results accumulate in `validator.validated_data`; `validator.operation_mode` signals `'create'` or `'update'`. See ADR 0008. `config` dispatches validation dynamically via `pipes/family/utils.py:get_validator_class(family)` — no hardcoded family imports in `config`.

**Key domain apps:**
- `domain` — `Entity`, `EntityVersion`, `EntityRelationship` models + all entity UI views and templates; single source of truth for all domain data regardless of family; `Entity.family` + `Entity.kind` drive schema/validator lookup; DAG traversal via PostgreSQL recursive CTEs (see ADR 0004)
- `config` — `ConfigRecord` model; TOML/JSON/YAML intake; state machine (DRAFT → VALIDATED → SUBMITTED); `ConfigRecord.context_kind` stores target entity kind (e.g. `'project_run'`, `'model'`, `'model_run'`, `'dataset'`) at create time; `ConfigRecord.effective_context_kind` property returns `context_kind` or infers from `anchor.kind` for legacy records; `ConfigRecordCreateView` accepts `?anchor=<pk>&kind=<kind>` params, validates anchor access by walking entity hierarchy, stores `anchor`+`context_kind`, redirects with `?kind=&anchor=` for bookmarkability; `ConfigRecordUpdateView` resolves `context_kind` from record (trusted), passes `kind`+`context` to validator (context key: `project` for `project_run`, `project_run` for `model`, `model` for `model_run`, `model_run` for `dataset`), handles `project_run`/`model`/`model_run`/`dataset` submit paths; redirect URL includes both `?kind=` and `?anchor=`; both config create and update pages show a "Config Context for [Kind]" panel (flat grey background, `fa-people-roof` icon, two-column `<dl>` showing ancestry with anchor highlighted in blue; top-level project configs show a muted message) via `_anchor_ancestors()` helper; config listing has "Top Kind" first column using `effective_context_kind|kind_label:kind_labels_singular`; `DefaultValidator` dispatches on `kind='project_run'`, `kind='model'`, `kind='model_run'`, `kind='dataset'` (flat `[[datasets]]`, requires `context['model_run']`); `DatasetValidator` wraps `DatasetSchemaV1`; `kind_label` template filter in `pipes/config/templatetags/config_tags.py`; `pre_delete` signal bulk-writes deletion note; config update page shows "Go to [Project]" button, Actions dropdown (see ADR 0005)
- `family` — `Family` + `FamilyKind` DB models; single `contrib/registry.json` lists all families as a JSON array; `sync_families` management command reads `contrib/registry.json` and upserts `Family` and `FamilyKind` rows; to add a family append to `registry.json` + add `contrib/<family>/` dir; `utils.get_validator_class(family)` loads validator via `Family.validator` dynamically; `utils.get_kind_label(family, kind)` resolves display labels via `FamilyKind`; `context_processors.active_family_context` injects `active_family`, `all_families`, `kind_labels` (dict of kind→label_plural), and `kind_labels_singular` (dict of kind→label) into every authenticated template; `SetFamilyView` at `POST /set-family/` persists active family in session; `views/` contains only `SetFamilyView`; `urls.py` registers only the `set-family/` route
- `diagram` — `DiagramRecord` model (ReactFlow JSON blob) + editor view; `diagram.entities` M2M links to `Entity`
- `catalog` — `CatalogEntry` model: versioned, immutable snapshots of a specific `EntityVersion` at publication time; `is_public` flag controls visibility (public = all users including anonymous, private = RBAC via `UserResourceBinding`/`GroupResourceBinding`); `catalog/utils.py:get_visible_catalog_entries(user, kind)` shared visibility helper used by all catalog views; all catalog templates use `kind_labels.catalog_model` / `kind_labels.catalog_dataset` (family-aware — IFAC renders "Tool"/"Tools" for catalog_model); `CatalogView` at `/catalog/` shows hero stats + recent entries (linked to detail pages) + "Add Catalog Entry" section; `CatalogModelListView` at `/catalog/models/` — page heading "Model Catalog", landscape card grid with `?type=` server-side filter, `fa-cube` icon, sharp-corner cards; `CatalogModelDetailView` at `/catalog/models/<pk>/` — page header with avatar + `[kind] title` + visibility badge + Admin-only Actions dropdown (delete); left col: `k-detail-table` with Details/Requirements/Other sections; right col: Sources/Collaborators/Record Info cards; breadcrumb: Catalog / Models / Model[pk]; `CatalogDatasetListView` at `/catalog/datasets/` — page heading "Dataset Catalog", same card grid layout with `?format=` filter by `data_format`, green `fa-database` avatar; `CatalogDatasetDetailView` at `/catalog/datasets/<pk>/` — same two-column layout as model detail; breadcrumb: Catalog / Datasets / Dataset[pk]; catalog entity kinds (`catalog_model`, `catalog_dataset`) are standalone — no relationships, no project hierarchy; ingestion via `_ingest_catalog_entries()` helper shared by `ConfigRecordUpdateView` and `ConfigSubmitAPI`; `catalog.css` independent stylesheet (includes `.k-detail-table` rules); sidebar Models + Datasets links both wired; submitting user receives Admin `UserResourceBinding` on each published entity
- `myspace` — user personal dashboard and all project views/APIs/templates; `MyspaceView` + all 24 `Project*` views in `views/`; `PipelineLoadAPI`, `PipelineSaveAPI`, `PipelineMetadataAPI`, `ProjectRunLoadAPI`, `ProjectRunSaveAPI` in `apis/`; all project templates (`project-list.html`, `project-overview.html`, `project-pipeline.html`, `project-run-list.html`, `project-run-detail.html`, `project-timeline.html`, `project-milestone-list.html`, `project-team-list.html`, `project-team-detail.html`, `project-model-list.html`, `project-model-detail.html`, `project-access-groups.html`, `project-access-roles.html`, `project-left-sidebar.html`, `project-dataset-list.html`, `project-dataset-detail.html`, `project-task-list.html`, `project-task-detail.html`) in `templates/`; `myspace.css` (includes `.k-detail-table` rules) in `static/css/`; `urls.py` owns `myspace/` + all project URL patterns + all 5 pipeline/run API URL patterns; `ProjectListView`, `ProjectMilestoneListView`, and `MyspaceView` all read family from session; UI labels (sidebar nav, page headings, breadcrumbs) use `kind_labels` and `kind_labels_singular` dicts; project/run/team/model listing tables all have a leading "Kind" column using `kind_labels_singular`; model listing has Kind/Name/Type/#Runs/ProjectRun/Schedule/Created columns; entity relationship hierarchy: project→project_run (`runs`), project_run→model (`requires`), model→model_run (`performs`), model_run→dataset (`produced`), dataset→task (`used`); left sidebar Datasets link wired to `project_dataset_list` (entity.pk); `ProjectDeleteView` deletes full entity subgraph via `downstream()` CTE; `ProjectRunDeleteView` deletes run + descendants; `ProjectModelDeleteView` deletes model + downstream; `ProjectDatasetListView` at `/project/<pk>/datasets/` scoped to `family=project.family` AND session family (project looked up with `family=active_family`), bulk ancestry walk (project_run/model/model_run per dataset); `ProjectDatasetDetailView` at full 5-pk ancestry URL shows all `DatasetSchemaV1` fields + context table + is_admin-gated delete + "+ Tasks" dropdown (From Config `?anchor=<ds_pk>&kind=task`, From Diagram) + inline tasks table (Name/Label/Status/Created, links to `project_task_detail`); `ProjectDatasetDeleteView` cascades via `downstream(dataset)`; `ProjectTaskListView` at `/project/<pk>/tasks/` shows all tasks project-wide with bulk ancestry walk (dataset/model_run/model/project_run per task); `ProjectTaskDetailView` at `/project/<pk>/tasks/<task_pk>/` (short 2-pk URL, ancestry walked at query time) shows full `Task` schema + context table; `ProjectTaskDeleteView` (Editor+, level 3 — intentionally more permissive than other entity deletes which require Admin) deletes task entity + relationships (leaf node, no downstream walk needed); dataset entities created with `family=anchor_model_run.family` (not config record family) to ensure family consistency; project overview has "+ [Run]" dropdown and "Actions" dropdown; project run detail has "+ [Models]" dropdown and "Actions" (Delete); model run detail has "+ [Dataset]" dropdown, inline datasets table linked to `project_dataset_detail`, and "Actions" (Delete); `ProjectRunListView` lists runs with "+ From Config/Diagram" buttons; `ProjectTeamListView` / `ProjectTeamDetailView` list and detail team entities; `ProjectModelListView` (includes `#model_run` count via bulk `performs` query) / `ProjectModelDetailView` (inline model runs table scoped via `performs` relationships, `#dataset` count per run, "+ Model Run" dropdown, Delete) / `ProjectModelRunDetailView` (all `ModelRunSchemaV1` fields, inline datasets table linked to detail, `project_run_entity` in context, "+ Dataset" dropdown, Delete) / `ProjectModelRunDeleteView`; `ProjectRunDetailView` renders the project run pipeline diagram (see ADR 0006, 0007, 0010, 0011)
- `access`, `accounts` — RBAC and user management
- `docs` — Wagtail CMS pages (served at `/docs/`)

---


## 3. The Architecture

This application is built with Django and PostgreSQL, and provides API, WEB, and CLI interfaces to
client users for interacting with PIPES. The PIPES documentation for user reference is developed on top of
Wagtail framework, which is very convenient for standalone and embeded documentation management along side
the web application.

Here's an overview of the high-level technology stack used in PIPES:

* API: REST API (Django REST Framework + drf-spectacular)
* WEB: Django template, React-based diagram editor (ReactFlow + Webpack)
* CLI: `click`-based CLI tool that consumes the REST API
* CMS: Documentation (or Docs) built on top of Wagtail - a content management system (CMS) framework


### 2.1 Authentication

This Django app `pipes/accounts` contains authentication and authorization codebase.

There are multiple auth backends integrated in this application, including

* Django's default auth backend - `DJANGO`
* Amazon Cognito auth backend - `COGNITO`

There is an environment variable `PIPES_AUTH_BACKEND` value to set the auth backend for auth, by default, it's `DJANGO`.


### 2.2 Authorization

This Django app `pipes/accounts` contains authentication and authorization codebase.

PIPES applies RBAC (Role-Based Access Control) on web pages and APIs.

#### Access Group

`AccessGroup` is used for user management, here are what we want:

* `AccessGroup` is a named, reusable group with multiple users.
* Each user is a member of a group via `GroupMembership`, which assigns them a role within that group.
* The groups are bound to specific objects (e.g. a Project, ConfigRecord) via `GroupResourceBinding`.
* A member's role in the group applies to every resource the group is bound to.
* `GroupResourceBinding` carries no role — role is determined by `GroupMembership.role`.
* One user could create one or multiple groups.
* `UserResourceBinding` is retained but scoped to creator auto-binding only (written by application code on resource creation). It is not exposed in the UI — all shared access goes through groups.

#### Access Role

Each user is assigned a role within an `AccessGroup` for managing access to resources.

| Role        | Level | Read Access                  | Write Access                              | User Management              |
|-------------|-------|------------------------------|-------------------------------------------|------------------------------|
| Viewer      | 1     | ✅ Read-only (project + downstream) | ❌ No write                          | ❌ No                        |
| Contributor | 2     | ✅ Like Viewer               | ⚠️ Limited (e.g. dataset check-in, no delete) | ❌ No                   |
| Editor      | 3     | ✅ Like Viewer               | ✅ Full write (including delete)          | ❌ No                        |
| Admin       | 4     | ✅ Like Editor               | ✅ Full write (including delete)          | ✅ Add/remove roles          |

**Per-kind delete thresholds:** Most entity delete views require Admin (level 4): project, project_run, model, model_run, dataset. Tasks (leaf-node workflow metadata) require only Editor (level 3) — intentional, so Editors managing workflows can clean up tasks without needing Admin rights.


### 2.3 Documentation (Docs)

PIPES ships its own documentation system built on Wagtail CMS, served under `/docs/`. Content is authored in the Wagtail admin at `/wagtialadmin/` and stored as `StreamField` rich text — no static site generator or separate deployment needed.

There are four Wagtail page types, each with a distinct purpose:

| Page Type   | Template                     | Description                                                                     |
|-------------|------------------------------|---------------------------------------------------------------------------------|
| `HomeDoc`   | `home-doc-page.html`         | Landing page for the documentation section. Max one instance.                   |
| `FullDoc`   | `full-doc-page.html`         | Standalone full-page documentation article, linked from the documentation menu. |
| `SideDoc`   | `side-doc-page.html`         | Embedded in the right sidebar of Django app pages as contextual help.           |
| `SchemaDoc` | `schema-doc-index-page.html` | Auto-generated schema reference pages. Max one instance, routable sub-paths.    |

**Docs navigation** is managed via the `DocsMenu` snippet (editable in Wagtail admin). Each `DocsMenuItem` links to a `FullDoc` page and is rendered in the left sidebar of the documentation section.

**Schema documentation** (`SchemaDoc`) is a special routable page that introspects registered Pydantic models and renders their fields, types, and defaults as a table. Schemas are registered in `pipes/docs/registry.py`:

```python
# pipes/docs/registry.py
SCHEMA_REGISTRY = {
    'project':    {'pydantic_model': ProjectSchema,    ...},
    'project_run': {'pydantic_model': ProjectRunSchema, ...},
}
```

Adding an entry to `SCHEMA_REGISTRY` and adding a `@path(...)` route on `SchemaDoc` exposes a new schema reference page at `/docs/<schema_name>/`.


### 2.4 REST API

APIs are built with Django REST Framework (DRF) and documented via `drf-spectacular`. All API endpoints are prefixed with `/api/`.

| URL                       | Description                              |
|---------------------------|------------------------------------------|
| `/api/schema/`            | OpenAPI schema (machine-readable)        |
| `/api/docs/`     | ReDoc interactive API documentation      |
| `/api/configs/create`  | Create project objects from a config file |
| `/api/configs/validate/` | Validate a config file (TOML/JSON/YAML) without persisting |

**Conventions:**
- API views are class-based (`APIView`) and live in `pipes/<app>/apis/`, separate from web views in `pipes/<app>/views/`.
- Authentication uses DRF's default session and token authentication. Token management is exposed at `/account/token/`.
- The web views and API views share the same underlying validator and business logic — neither layer duplicates domain rules.
- API responses use standard DRF `Response` with HTTP status codes. Validation errors return `400` with an `errors` key; server faults return `500` with an `error` key.


### 2.5 Frontend Web

The frontend is a hybrid architecture — Django templates are the primary rendering layer, with targeted React islands and Alpine.js for interactivity.

#### Django Templates (primary)

All pages are server-rendered Django templates that extend `pipes/base/templates/base.html`. The base template provides a three-column layout (collapsible left sidebar, main content, resizable right sidebar), top navigation, and footer. Per-page templates override `{% block content %}`, `{% block left_sidebar %}`, and `{% block right_sidebar %}`.

The following libraries are vendored and loaded globally in `base.html`:

| Library      | Purpose                                        |
|--------------|------------------------------------------------|
| Bootstrap 5  | Layout, components, and utility classes        |
| Font Awesome | Icons                                          |
| Alpine.js    | Lightweight reactivity within Django templates |
| HTMX         | AJAX, partial page updates without full JS     |

**Alpine.js** is the preferred approach for adding reactive behavior (toggling, form state, conditional rendering) directly inside Django templates without writing a separate JS bundle. Use `x-data`, `x-show`, `x-on`, etc. inline on HTML elements.

**htmx** can be used to swap HTML fragments returned by Django views, enabling dynamic updates without a full page reload.

#### ReactFlow (diagram editor + pipeline viewers)

Three Webpack entry points produce three bundles:

| Entry | Source | Bundle | Template |
|-------|--------|--------|----------|
| `reactflow` | `src/index.jsx` | `reactflow.js` | `diagram-create.html` (editor) |
| `projectPipeline` | `src/project-pipeline/index.jsx` | `projectPipeline.js` | `project-pipeline.html` |
| `projectRunPipeline` | `src/project-run-pipeline/index.jsx` | `projectRunPipeline.js` | `project-run-detail.html` |

The `project-pipeline/` bundle exposes `window.initProjectPipelineViewer(canvas, panel)`.
The `project-run-pipeline/` bundle exposes `window.initProjectRunPipelineViewer(canvas, panel, runMeta)`.

Shared code lives in `src/common/`: `AttributePanel.jsx` (handles node + edge selection, three states: node selected with editable metadata + Save, edge selected with read-only handoff table, default run metadata with `id='__run__'` sentinel), `layout.js` (ELK layout constants and `applyElkLayout`), and `nodes/` (all 8 node components: `BaseNode.jsx` plus per-kind wrappers). Both viewer bundles import from `../common/` — neither cross-imports the other.

Bundles are output to `reactflow/dist/`, volume-mounted to `static/bundles/` in Docker.

The Webpack `watch` mode runs automatically via the `webpack` Docker service during development. Bundles are output to `reactflow/dist/`, which is volume-mounted to `static/bundles/`.

#### Top Navigation (authenticated)

The authenticated top nav bar (inside `base.html`) has two groups:

| Side | Links |
|------|-------|
| Left | MySpace · Catalog · **Settings** · \| · Documentation |
| Right | User name (account detail) · Logout |

**Settings** (`fa-gear`) links to `access_group_list` and is the entry point to the access
management section. Each section of the app has its own left sidebar template:

| Section | Sidebar template |
|---------|-----------------|
| MySpace (projects, sources) | `myspace-left-sidebar.html` |
| Project sub-pages (overview, pipeline, timeline, etc.) | `project-left-sidebar.html` — static template; no nav_items context variable |
| Settings (access groups, roles) | `access-left-sidebar.html` |

#### Container Size

Before the user login, please bootstrap v5 `.container` attribute for content.

After the user login, the page layout is with `.container-fluid`. However, within the `.main-content`, please use `.container-fluid` as well. Otherwise,  the white space if left and right areas within main-content are too wide.

If on large screen, please keep right sidebar expanded.

#### Theme Standards

One of the design characteristics is the use of high-contrast, bright colors paired with dark colors.
The text showing each color's hexadecimal number is in the color (black or white)
that passes the WebAIM 508 color contrast checker (WCAG AA level).

**Color Series**
Blue
#0079C2

Bright blue
#00A3E4

Green
#7DA544

Bright green
#9ECE42

Yellow
#FFC423

Orange
#EE9521

Light gray
#D1D5D8

Dark gray
#626D72

**Buttons**

Buttons are used when you want a user to take an action (submit, cancel, delete, add to cart) that will affect the front end or back end of the website. Buttons should not be used as links to direct users to other pages.

Avoid using multiple buttons on a page. Less popular or less important actions should be visually styled as links. On forms, best practices for user interface design advise that secondary actions, such as CANCEL or RESET, also be styled as links.

For an effective call-to-action, use one to three words rather than a long descriptive phrase.

The green button is commonly used for calls to action. It is required for form submissions.
The blue button is used for actions that are not form submissions.
The white button is used for optional tasks such as the Share/Email links at the bottom of each page.
The gray button is used for actions that are not form submissions.

**Button size rule:** Never use `btn-sm` for primary, destructive, or navigation action buttons on page headers or forms. Use the default Bootstrap button size (`btn` without a size modifier) for all such buttons to ensure they are comfortably clickable. Reserve `btn-sm` only for compact in-table or inline icon-only controls where space is genuinely constrained.

**Button color rule:** Primary actions (create, add, submit) use blue `#0079C2`. Destructive actions (delete) use `btn-outline-danger`. Navigation/secondary actions (cancel, back) use `btn-outline-secondary`. Do not use green `#7DA544` for navigation or secondary buttons.

**Tables**

Table with Basic Rows

```html
<table class="table k-table"><caption>Table Caption</caption>

 <thead><tr><th scope="col">#</th><th scope="col" data-role="resizable">First Name</th><th scope="col">Last Name</th><th scope="col">Username</th></tr></thead><tbody><tr><th scope="row">1</th><td>Mark</td><td>Otto</td><td>@mdo</td></tr><tr style=""><th scope="row">2</th><td>Jacob</td><td>Thornton</td><td>@jthorn</td></tr><tr><td class="subhead" colspan="4">Table Sub-Header</td></tr><tr style=""><th scope="row">3</th><td>Larry</td><td>the Bird</td><td>@lbird</td></tr><tr><th scope="row">4</th><td>Karen</td><td>Jones</td><td>@kjones</td></tr></tbody></table>

```

Table with Striped Rows
```html
<h2 class="padtop mb-4">Striped Rows</h2><div class="table-responsive padtop"><table class="table table-striped k-table"><caption>Table Caption</caption>

 <thead><tr><th scope="col">#</th><th scope="col" data-role="resizable" style="">First Name</th><th scope="col">Last Name</th><th scope="col">Username</th></tr></thead><tbody><tr style=""><th scope="row">1</th><td style="">Mark</td><td>Otto</td><td>@mdo</td></tr><tr style=""><th scope="row">2</th><td>Jacob</td><td>Thornton</td><td>@jthorn</td></tr><tr style=""><th scope="row">3</th><td>Larry</td><td style="">the Bird</td><td>@lbird</td></tr><tr><th scope="row">4</th><td>Karen</td><td style="">Jones</td><td>@kjones</td></tr></tbody></table>
```


### 2.6 Command-line Interface (CLI)

A Python Click-based CLI packaged separately via `pyproject.toml` (package name `nlr-pipes`, entry point `pipes`). It authenticates against the PIPES REST API and stores credentials locally via `cli/settings.py`. Built with `hatchling`.

Here are some CLI command examples,

Login
```bash
$ pipes login
```

List projects
```bash
$ pipes project list
```

Please see @cli/README.md for more examples.
---

## 4. Architecture Decision Records (ADRs)

All significant architectural and application design decisions are captured as ADRs in `docs/ADRs/`.
ADRs are the authoritative record of why the system is designed the way it is. Consult the
relevant ADRs when brainstorming or before making dany changes to the codebase, and document new decisions as ADRs before implementation begins.

After ADR file created or name updated, please update the table below.


| ADR | File | Description |
|-----|------|-------------|
| 0001 | `docs/ADRs/0001-domain-models.md` | Core entity vocabulary, relationships, domain layers |
| 0002 | `docs/ADRs/0002-user-authentication.md` | Email-based login, self-service registration with email activation, AWS SES v2 email backend |
| 0003 | `docs/ADRs/0003-user-authorization.md` | RBAC design — role at the membership level, `AccessGroup`, `GroupMembership`, `GroupResourceBinding`, `UserResourceBinding` (creator auto-binding only, not displayed in collaborator list), effective role resolution; Settings nav, access-left-sidebar, My Groups listing |
| 0004 | `docs/ADRs/0004-domain-entity.md` | Domain entity graph in `pipes/domain` — `Entity` + `EntityVersion` + `EntityRelationship`; `Entity.family` + `Entity.kind` drive schema/validator lookup; DAG traversal via PostgreSQL CTEs; config and diagram as dual interfaces; `DiagramRecord.data` stores full ReactFlow `toObject()` JSON; `CatalogEntry` links to `EntityVersion`; `_contains` system edge label for generic project ownership (§5b) |
| 0005 | `docs/ADRs/0005-config-intake.md` | Config and diagram intake — `ConfigRecord` state machine + `context_kind` field + `effective_context_kind` property; `ConfigRecordCreateView` (create-only, stores `anchor`+`context_kind`, ancestor walk for access check, redirects with `?kind=&anchor=`); `ConfigRecordUpdateView` (edit/validate/submit, context-aware validator dispatch + `_anchor_ancestors()` for "Config Context" panel, `project_run`/`model`/`model_run`/`dataset` submit paths); "Config Context" panel shown on both create and update pages; config listing "Top Kind" first column; `DefaultValidator` gains `context` param + `project_run`/`model`/`model_run`/`dataset` dispatch; `ModelRunValidator` + `DatasetValidator`; entity hierarchy: `runs`/`requires`/`performs`/`produced`; `kind_label` template filter; IDOR guard, role-based: Contributor for save, Editor for submit |
| 0006 | `docs/ADRs/0006-family-contrib.md` | Validator registry in `pipes/family` — `Family` + `FamilyKind` models; single `contrib/registry.json` array lists all families; `sync_families` reads it; ifac kinds: Use Case, Scenario, Tool, Tool Run, Dataset; project left sidebar nav labels use `kind_labels`; `ProjectRunListView` has "+ From Config" and "+ From Diagram" buttons |
| 0007 | `docs/ADRs/0007-default-family.md` | Default family — 7 kind definitions; entity hierarchy `runs`/`requires`/`performs`/`produced`; project/run/team/model listings with "Kind" column; project overview ("+ [Run]" dropdown + Actions); project run detail ("+ [Models]" dropdown + Actions with delete modal listing downstream); model run detail ("+ [Dataset]" dropdown + inline datasets table linked to detail + `project_run_entity` in context); `ProjectDatasetListView` (project-scoped, bulk ancestry walk) + `ProjectDatasetDetailView` (full 5-pk URL, `is_admin`-gated delete, inline tasks table) + `ProjectDatasetDeleteView` (cascades via `downstream()`); `ProjectTaskListView` (project-scoped flat list, bulk ancestry walk) + `ProjectTaskDetailView` (short 2-pk URL, full Task schema, Editor+ delete) + `ProjectTaskDeleteView` (Editor/level 3, leaf-node delete); `ProjectDeleteView` + `ProjectRunDeleteView` + `ProjectModelDeleteView`; `ProjectModelRunDetailView` + `ProjectModelRunDeleteView`; `ProjectModelDetailView` (inline model runs, `#dataset` count); `ProjectRunListView` (+ From Config/Diagram); sidebar Datasets + Tasks links active; `ProjectTimelineView` (Frappe Gantt) |
| 0008 | `docs/ADRs/0008-validator-design.md` | Validator design — `DefaultValidator` as orchestrator, per-kind sub-validators (`ProjectValidator`, `ProjectRunValidator`, `ModelValidator`, `TeamValidator`, `DatasetValidator`, `TaskValidator`, `CatalogModelValidator`, `CatalogDatasetValidator`) extending `BaseValidator`, two-layer validation (Pydantic then domain rules), fail-fast sequencing, `validated_data` dict, `operation_mode`, cross-kind date containment rules, catalog kinds require no context, extensibility pattern |
| 0009 | `docs/ADRs/0009-pipeline-viewer.md` | Pipeline viewer — canonical `DiagramRecord` per project/project_run via `anchor` FK + `view='pipeline'` + signal; elkjs auto-layout; per-kind ReactFlow node components; attribute panel (generic key-value metadata, inline edit, Save); Save button rendered into a toolbar div above the canvas (right-aligned, state-aware: "· Unsaved" amber when dirty, "Saved" grey when clean); pipeline API in `pipes/myspace/apis/`; Phase 2 edit mode deferred |
| 0010 | `docs/ADRs/0010-project-run-viewer.md` | Project run viewer — `ModelHandoff` + `ModelTopology` schemas; `topology` field on `ProjectRunSchemaV1`; `EntityRelationship.metadata` JSONField; handoff edge creation in config submission; `ProjectRunDetailView` + `ProjectRunLoadAPI` + `ProjectRunSaveAPI`; `ProjectRunPipelineViewer` React component (model nodes + handoff edges only, default panel shows run metadata); `AttributePanel` in `src/common/` handles edge selection (handoff list); shared components (`AttributePanel`, all nodes, ELK layout utilities) in `src/common/` |
| 0011 | `docs/ADRs/0011-family-context.md` | Family context — session-backed active family via `request.session['active_family']`; `SetFamilyView` at `POST /set-family/` (registered in `pipes/family/urls.py`); `active_family_context` context processor injects `active_family`, `all_families`, `kind_labels` (dict of kind→label_plural for active family), and `kind_labels_singular` (dict of kind→label) into every template; borderless `fa-people-roof` family selector in subnav right side (`base.html`) with "Family Options" dropdown header; `ProjectListView`, `ProjectMilestoneListView`, `MyspaceView`, `ConfigRecordListView`, `DiagramRecordListView`, `AccessRoleListView` all read family from session; UI labels (sidebar nav including project-left-sidebar.html, page headings, breadcrumbs) use `kind_labels` and `kind_labels_singular` across all project pages (listing, overview, runs, pipeline, timeline, teams, models, access groups/roles) and MySpace dashboard |
| 0012 | `docs/ADRs/0012-catalog-design.md` | Catalog design — `CatalogEntry` model with `is_public` flag; `catalog_model` + `catalog_dataset` kinds in registry (both `default` and `ifac`); `CatalogModelSchema` + `CatalogDatasetSchema`; `CatalogModelValidator` + `CatalogDatasetValidator`; `DefaultValidator` dispatches on catalog kinds (no context required, flat array); `_ingest_catalog_entries()` shared helper in `ConfigRecordUpdateView` used by web submit and `ConfigSubmitAPI`; `get_visible_catalog_entries(user, kind)` in `catalog/utils.py`; `CatalogView` at `/catalog/` (hero + recent panels linked to detail + Add entry); `CatalogModelListView` at `/catalog/models/` ("Model Catalog" heading, landscape card grid, `?type=` filter, `fa-cube` icon); `CatalogModelDetailView` at `/catalog/models/<pk>/` (page header with `[kind] title` + visibility badge + Actions dropdown, `k-detail-table` left col, Sources/Collaborators/Record Info right col); `CatalogDatasetListView` at `/catalog/datasets/` ("Dataset Catalog" heading, `?format=` filter, green `fa-database` icon); `CatalogDatasetDetailView` at `/catalog/datasets/<pk>/` (same layout as model detail); `catalog.css` independent stylesheet (includes `.k-detail-table` rules); sidebar Models + Datasets links wired |


## 5. Documentation Maintenance

After any code change, update all affected documentation in the same commit or PR:

- **ADRs** (`docs/ADRs/`) — update the relevant ADR when its documented behavior changes: URL patterns, view names, template structure, schema fields, API contracts, or frontend architecture. Update the `**Updated:**` date line. Update the ADR table in this file.
- **CLAUDE.md** — update the project structure tree, key domain apps description, and any other section that describes the changed code.
- **README.md** — update if setup steps, environment variables, or developer workflow change.
- **`cli/README.md`** — update if CLI commands change.

ADRs describe the **current system** — not its history. State facts directly; do not use change-history language ("was removed", "was added", "was renamed").

---

## 6. Agent Skills

This project uses [Superpowers](https://github.com/obra/superpowers) for AI-assisted development.
Please refer to its Github resources to apply latest skills.

Before implementing any feature or making changes to the domain model, authentication, or
authorization, read the relevant ADRs in `docs/ADRs/` (listed in § 4 above).


## 7. Automated Testing

This project using `docker-compose` with `postgres`, `app`, and `webapp` containers for local development.

If you need to run Django test cases, please use `docker compose exec app python manage.py test <test-paths> --settings pipes.settings.local` command to run tests.

DO NOT use any other virtual environment like `.venv`, or ones created from `pyenv`.

