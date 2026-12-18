# Architecture

This application is built with Django and PostgreSQL, and provides API, WEB, and CLI interfaces to
client users for interacting with PIPES. The PIPES documentation for user reference is developed on top of
Wagtail framework, which is very convenient for standalone and embeded documentation management along side
the web application.

Technology stack:

* API: REST API (Django REST Framework + drf-spectacular)
* WEB: Django template, React-based diagram editor (ReactFlow + Webpack)
* CLI: `click`-based CLI tool that consumes the REST API
* EMAIL: `pipes/notification` builds and sends every email (SES in production; one `.eml` file per email under `local-emails/` in development), ADR 0042
* CMS: Documentation (or Docs) built on top of Wagtail - a content management system (CMS) framework


## Authentication

The Django app `pipes/accounts` contains authentication and authorization codebase.

Multiple auth backends are integrated:

* Django's default auth backend - `DJANGO`
* Amazon Cognito auth backend - `COGNITO`

Set the `PIPES_AUTH_BACKEND` environment variable to select the auth backend; default is `DJANGO`.


## Authorization

PIPES applies RBAC (Role-Based Access Control) on web pages and APIs.

### Access Group

`AccessGroup` is used for user management:

* `AccessGroup` is a named, reusable group with multiple users.
* Each user is a member of a group via `GroupMembership`, which assigns them a role within that group.
* The groups are bound to specific objects (e.g. a Project, ConfigRecord) via `GroupResourceBinding`.
* A member's role in the group applies to every resource the group is bound to.
* `GroupResourceBinding` carries no role — role is determined by `GroupMembership.role`.
* One user could create one or multiple groups.
* `UserResourceBinding` is retained but scoped to creator auto-binding only (written by application code on resource creation). It is not exposed in the UI — all shared access goes through groups.

### Access Role

Each user is assigned a role within an `AccessGroup` for managing access to resources.

| Role        | Level | Read Access                  | Write Access                              | User Management              |
|-------------|-------|------------------------------|-------------------------------------------|------------------------------|
| Viewer      | 1     | ✅ Read-only (project + downstream) | ❌ No write                          | ❌ No                        |
| Contributor | 2     | ✅ Like Viewer               | ⚠️ Limited (e.g. dataset check-in, no delete) | ❌ No                   |
| Editor      | 3     | ✅ Like Viewer               | ✅ Full write (including delete)          | ❌ No                        |
| Admin       | 5     | ✅ Like Editor               | ✅ Full write (including delete)          | ✅ Add/remove roles          |

**Per-kind delete thresholds:** Most entity delete views require Admin (level 5): project, project_run, model, model_run, dataset. Tasks (leaf-node workflow metadata) require only Editor (level 3) — intentional, so Editors managing workflows can clean up tasks without needing Admin rights.


## Documentation (Docs)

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


## REST API

APIs are built with Django REST Framework (DRF) and documented via `drf-spectacular`. All API endpoints are prefixed with `/api/`.

| URL                       | Description                              |
|---------------------------|------------------------------------------|
| `/api/schema/`            | OpenAPI schema (machine-readable)        |
| `/api/docs/`              | ReDoc interactive API documentation      |
| `/api/configs/create`     | Create project objects from a config file |
| `/api/configs/validate/`  | Validate a config file (TOML/JSON/YAML) without persisting |

**Conventions:**
- API views are class-based (`APIView`) and live in `pipes/<app>/apis/`, separate from web views in `pipes/<app>/views/`.
- Authentication uses DRF's default session and token authentication. Token management is exposed at `/account/token/`.
- The web views and API views share the same underlying validator and business logic — neither layer duplicates domain rules.
- API responses use standard DRF `Response` with HTTP status codes. Validation errors return `400` with an `errors` key; server faults return `500` with an `error` key.


## Frontend Web

The frontend is a hybrid architecture — Django templates are the primary rendering layer, with targeted React islands and Alpine.js for interactivity.

### Django Templates (primary)

All pages are server-rendered Django templates that extend `pipes/base/templates/base.html`. The base template provides a three-column layout (collapsible left sidebar, main content, resizable right sidebar), top navigation, and footer. Per-page templates override `{% block content %}`, `{% block left_sidebar %}`, and `{% block right_sidebar %}`.

The following libraries are vendored and loaded globally in `base.html`:

| Library      | Purpose                                        |
|--------------|------------------------------------------------|
| Bootstrap 5  | Layout, components, and utility classes        |
| Font Awesome | Icons                                          |
| Alpine.js    | Lightweight reactivity within Django templates |
| HTMX         | AJAX, partial page updates without full JS     |

**Alpine.js** is the preferred approach for adding reactive behavior (toggling, form state, conditional rendering) directly inside Django templates without writing a separate JS bundle. Use `x-data`, `x-show`, `x-on`, etc. inline on HTML elements.

**htmx** can be used to swap HTML fragments returned by Django views, enabling dynamic updates without a full page reload. When a request uses `hx-select`, only the selected element is inserted and the rest of the response is discarded, so every control inside a swapped element must target something that is inside that element or already on the page (for example a Bootstrap modal rendered once, outside the swap, and filled in from the clicked button). A `data-bs-target` pointing at a modal that exists only in the discarded part of the response makes Bootstrap throw `Cannot read properties of undefined (reading 'backdrop')`; see the access bars in ADR 0022.

**CSRF tokens.** Production sets `CSRF_COOKIE_HTTPONLY = True`, so JavaScript cannot read the `csrftoken` cookie; `base.js` only adds an `X-CSRFToken` header to htmx requests when the cookie happens to be readable (local development), so it must never be what a request relies on. Every state-changing request carries its token from the page itself:
- A `<form>` (including `hx-post` forms) contains `{% csrf_token %}`.
- A `fetch` or `hx-headers` call takes the token from the DOM: a `data-csrf-token="{{ csrf_token }}"` attribute on the element the script drives, or `document.querySelector('[name=csrfmiddlewaretoken]')`. Never `document.cookie`.
- `{% include "…" with … only %}` isolates the template context, and `csrf_token` is part of it. An isolated include that renders `{% csrf_token %}` or `{{ csrf_token }}`, directly or through a nested include, must be passed `csrf_token=csrf_token` at every `only` hop; otherwise the form renders without a token and the POST is answered with 403 by `CsrfViewMiddleware` before the view runs.
- Tests that post to a view directly do not exercise this, because Django's test client skips CSRF checks. Cover a form with `Client(enforce_csrf_checks=True)` and the token scraped from the rendered page (`pipes/catalog/tests/test_catalog_manage_csrf.py`).

### ReactFlow (diagram editor + pipeline viewers)

Three Webpack entry points produce three bundles:

| Entry | Source | Bundle | Template |
|-------|--------|--------|----------|
| `reactflow` | `src/index.jsx` | `reactflow.js` | `diagram-create.html` (editor) |
| `projectPipeline` | `src/project-pipeline/index.jsx` | `projectPipeline.js` | `project-pipeline.html` |
| `projectRunPipeline` | `src/project-run-pipeline/index.jsx` | `projectRunPipeline.js` | `project-run-detail.html` |

The `project-pipeline/` bundle exposes `window.initProjectPipelineViewer(canvasEl, attrPanelEl, toolbarEl, projectMeta, updateUrls)`.
The `project-run-pipeline/` bundle exposes `window.initProjectRunPipelineViewer(canvasEl, attrPanelEl, runMeta, toolbarEl, updateUrls)`.

Shared code lives in `src/common/`: `AttributePanel.jsx` (handles node + edge selection, three states: node selected, edge selected with read-only handoff table, default run metadata with `id='__run__'` sentinel; a `project`/`project_run`/`team`/`model`/`model_run`/`dataset`/`task` node shows the structured `FieldsView.jsx` and a stage badge, and its Edit button opens the update page in `EditDrawer.jsx`; the panel itself never writes metadata, ADR 0031, ADR 0033, ADR 0034, ADR 0035, ADR 0036), `panelLogic.js` (pure panel logic, tested in `reactflow/tests/`), `layout.js` (ELK layout constants and `applyElkLayout`), and `nodes/` (all 8 node components: `BaseNode.jsx` plus per-kind wrappers). Both viewer bundles import from `../common/` — neither cross-imports the other.

Bundles are output to `reactflow/dist/`, volume-mounted to `static/bundles/` in Docker. The Webpack `watch` mode (development build) runs automatically via the `webpack` Docker service. `static/bundles/` is committed: after a change under `reactflow/src/`, run `docker compose exec webpack npm run build` (production build) and commit the changed bundles, not the development rewrite (see `deployment/host/container.md`).

### Top Navigation (authenticated)

The authenticated top nav bar (inside `base.html`) has two groups:

| Side | Links |
|------|-------|
| Left | Project Space · Catalog Space · **Settings** · \| · Documentation (small caps) |
| Right | User name (account detail) · Logout |

**Settings** (`fa-gear`) links to `access_group_list` and is the entry point to the access management section. Each section of the app has its own left sidebar template:

| Section | Sidebar template |
|---------|-----------------|
| Project Space (projects, configs; `/project-space/`) | `myproject-left-sidebar.html` |
| Project sub-pages (overview, pipeline, timeline, etc.) | `project-left-sidebar.html` — static template; no nav_items context variable |
| Settings (access groups, roles) | `access-left-sidebar.html` |

### Layout and Style Conventions

Pre-login pages use Bootstrap's `.container`; post-login pages (and `.main-content`) use `.container-fluid`. Right sidebar stays expanded on large screens.

**Color Series** — the lab's web standard. Each color's hex text is rendered black/white per WebAIM 508 (WCAG AA):

| Name        | Hex       |
|-------------|-----------|
| Blue        | `#0079C2` |
| Bright blue | `#00A3E4` |
| Green       | `#7DA544` |
| Bright green| `#9ECE42` |
| Yellow      | `#FFC423` |
| Orange      | `#EE9521` |
| Light gray  | `#D1D5D8` |
| Dark gray   | `#626D72` |

**Section titles:** the blue left-sidebar section titles and the top-nav links use small caps (`font-variant: small-caps`; capital first letters, smaller capitals for the rest).

**Button size rule:** default Bootstrap size (no `btn-sm`) for primary/destructive/navigation buttons on headers and forms; `btn-sm` only for compact in-table/icon-only controls.

**Button color rule:** primary actions (create, add, submit) use blue `#0079C2`; destructive actions (delete) use `btn-outline-danger`; navigation/secondary actions (cancel, back) use `btn-outline-secondary`. Do not use green `#7DA544` for navigation or secondary buttons.

**Corner rule:** square corners everywhere. Containers, cards, buttons, inputs, selects, tables, dropdowns, modals, alerts, tabs and images have no rounded corners. Only indicators stay rounded: badges and pills, avatars and icon tiles, step markers and dots, radio buttons and switches, spinners and diagram connection handles. One rule at the top of `pipes/home/static/css/base.css` enforces it site-wide (Bootstrap's `--bs-border-radius*` variables set to 0, plus `border-radius: 0 !important` on every element outside an exception list), so new CSS never needs `border-radius: 0`. A new indicator that should stay rounded joins that exception list, or uses `.rounded-pill`/`.rounded-circle`, or `.icon-tile` for a small rounded square behind an icon.

**Breadcrumb rule:** an entity crumb reads `<Kind label> [<name>]` (for example `Project [Grid Study]`, `Catalog [Grid Solutions Catalog]`, `Tool [My Tool]`), never the primary key; names are truncated to 40 characters. Catalog pages run Catalog Space / Catalogs / Catalog [name] / Browse, Manage or the item; a catalog config page runs Catalog Space / Tools (or Datasets) / Config [name].

**Confirm rule:** every confirmation is a centered Bootstrap modal (`modal-dialog-centered`) with a question, a short list of consequences, Cancel and the action button. Never use the browser's `confirm()`; form errors show inline under the field, not in an `alert()`.

Table markup conventions (`.k-table`, striped rows, etc.) follow existing templates — check those directly rather than this doc for exact markup.


## Command-line Interface (CLI)

A Python Click-based CLI packaged separately via `pyproject.toml` (package name `nlr-pipes`, entry point `pipes`). It authenticates against the PIPES REST API and stores credentials locally via `cli/settings.py`. Built with `hatchling`.

See @cli/README.md for full CLI usage examples.
