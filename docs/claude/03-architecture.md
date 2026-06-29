# Architecture

This application is built with Django and PostgreSQL, and provides API, WEB, and CLI interfaces to
client users for interacting with PIPES. The PIPES documentation for user reference is developed on top of
Wagtail framework, which is very convenient for standalone and embeded documentation management along side
the web application.

Technology stack:

* API: REST API (Django REST Framework + drf-spectacular)
* WEB: Django template, React-based diagram editor (ReactFlow + Webpack)
* CLI: `click`-based CLI tool that consumes the REST API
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
| Admin       | 4     | ✅ Like Editor               | ✅ Full write (including delete)          | ✅ Add/remove roles          |

**Per-kind delete thresholds:** Most entity delete views require Admin (level 4): project, project_run, model, model_run, dataset. Tasks (leaf-node workflow metadata) require only Editor (level 3) — intentional, so Editors managing workflows can clean up tasks without needing Admin rights.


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

**htmx** can be used to swap HTML fragments returned by Django views, enabling dynamic updates without a full page reload.

### ReactFlow (diagram editor + pipeline viewers)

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

### Top Navigation (authenticated)

The authenticated top nav bar (inside `base.html`) has two groups:

| Side | Links |
|------|-------|
| Left | MySpace · Catalog · **Settings** · \| · Documentation |
| Right | User name (account detail) · Logout |

**Settings** (`fa-gear`) links to `access_group_list` and is the entry point to the access management section. Each section of the app has its own left sidebar template:

| Section | Sidebar template |
|---------|-----------------|
| MySpace (projects, sources) | `myspace-left-sidebar.html` |
| Project sub-pages (overview, pipeline, timeline, etc.) | `project-left-sidebar.html` — static template; no nav_items context variable |
| Settings (access groups, roles) | `access-left-sidebar.html` |

### Container Size

Before the user login, use bootstrap v5 `.container` attribute for content.

After the user login, the page layout uses `.container-fluid`. Within `.main-content`, also use `.container-fluid` — otherwise the white space in left and right areas within main-content is too wide.

If on large screen, keep right sidebar expanded.

### Theme Standards

One of the design characteristics is the use of high-contrast, bright colors paired with dark colors.
The text showing each color's hexadecimal number is in the color (black or white)
that passes the WebAIM 508 color contrast checker (WCAG AA level).

**Color Series**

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


## Command-line Interface (CLI)

A Python Click-based CLI packaged separately via `pyproject.toml` (package name `nlr-pipes`, entry point `pipes`). It authenticates against the PIPES REST API and stores credentials locally via `cli/settings.py`. Built with `hatchling`.

See @cli/README.md for full CLI usage examples.
