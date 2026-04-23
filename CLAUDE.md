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

## 2. The Architecture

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

There are multiple auth backends integrated in this application, including

* Django's default auth backend - `DJANGO`
* Amazon Cognito auth backend - `COGNITO`

There is an environment variable `PIPES_AUTH_BACKEND` value to set the auth backend for auth, by default, it's `DJANGO`.


### 2.2 Authorization

PIPES applies RBAC (Role-Based Access Control) on web pages and APIs.

#### Access Group

`AccessGroup` is used for user management, here are what we want:

* `AccessGroup` is a group with multiple users.
* The groups are bound to specific objects (e.g. a Project) via `GroupBinding` for regarding resources.
* The users in access group could access the bound resources based on their role (see Access Role definition below) in group.
* It is `ManyToMany` relationship between `AccessGroup` and `User`.
* One user could create one or multiple groups.

#### Access Role

Each user is assigned a role within an `AccessGroup` for managing access to resources.

| Role        | Level | Read Access                  | Write Access                              | User Management              | Ownership Transfer |
|-------------|-------|------------------------------|-------------------------------------------|------------------------------|--------------------|
| Viewer      | 1     | ✅ Read-only (project + downstream) | ❌ No write                          | ❌ No                        | ❌ No              |
| Contributor | 2     | ✅ Like Viewer               | ⚠️ Limited (e.g. dataset check-in, no delete) | ❌ No                   | ❌ No              |
| Editor      | 3     | ✅ Like Viewer               | ✅ Full write (including delete)          | ❌ No                        | ❌ No              |
| Admin       | 4     | ✅ Like Editor               | ✅ Full write (including delete)          | ✅ Add/remove roles          | ❌ No              |
| Owner       | 5     | ✅ Like Admin                | ✅ Full write (including delete)          | ✅ Add/remove roles          | ✅ Yes             |


### 2.3 Documentation (Docs)

PIPES ships its own documentation system built on Wagtail CMS, served under `/docs/`. Content is authored in the Wagtail admin at `/admin/docs/` and stored as `StreamField` rich text — no static site generator or separate deployment needed.

There are four Wagtail page types, each with a distinct purpose:

| Page Type   | Template                     | Description                                                                  |
|-------------|------------------------------|------------------------------------------------------------------------------|
| `HomeDoc`   | `home-doc-page.html`         | Landing page for the docs section. Max one instance.                         |
| `FullDoc`   | `full-doc-page.html`         | Standalone full-page documentation article, linked from the docs menu.       |
| `SideDoc`   | `side-doc-page.html`         | Embedded in the right sidebar of Django app pages as contextual help.        |
| `SchemaDoc` | `schema-doc-index-page.html` | Auto-generated schema reference pages. Max one instance, routable sub-paths. |

**Docs navigation** is managed via the `DocsMenu` snippet (editable in Wagtail admin). Each `DocsMenuItem` links to a `FullDoc` page and is rendered in the left sidebar of the docs section.

**Schema documentation** (`SchemaDoc`) is a special routable page that introspects registered Pydantic models and renders their fields, types, and defaults as a table. Schemas are registered in `pipes/docs/registry.py`:

```python
# pipes/docs/registry.py
SCHEMA_REGISTRY = {
    'project': {'pydantic_model': ProjectSchema, ...},
    'phase':   {'pydantic_model': PhaseSchema,   ...},
}
```

Adding an entry to `SCHEMA_REGISTRY` and adding a `@path(...)` route on `SchemaDoc` exposes a new schema reference page at `/docs/<schema_name>/`.


### 2.4 REST API

APIs are built with Django REST Framework (DRF) and documented via `drf-spectacular`. All API endpoints are prefixed with `/api/`.

| URL                       | Description                              |
|---------------------------|------------------------------------------|
| `/api/schema/`            | OpenAPI schema (machine-readable)        |
| `/api/docs/`              | ReDoc interactive API documentation      |
| `/api/configfile/create`  | Create project objects from a config file |
| `/api/configfile/validate/` | Validate a config file (TOML/JSON/YAML) without persisting |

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

#### ReactFlow (diagram editor)

A standalone React app using `@xyflow/react` (v12), bundled with Webpack. Entry points are `editor.js` and `index.js`. The bundle is served as a Django static file consumed by templates in `pipes/diagram/`.

The diagram editor (`pipes/diagram/`) uses React via the `@xyflow/react` library. This is the only part of the UI built as a compiled React app. The source lives in `reactflow/src/` and is bundled by Webpack into `static/bundles/reactflow.js`. Django templates load this bundle as a static file:

```
reactflow/src/editor.js   →   Webpack   →   static/bundles/reactflow.js
                                               ↓
                                   pipes/diagram/templates/diagram-create.html
```

The Webpack `watch` mode runs automatically via the `webpack` Docker service during development. Bundles are output to `reactflow/dist/`, which is volume-mounted to `static/bundles/`.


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


## 3. Project Structure

The project directory structure/layout is shown below:

```
nlr-pipes/
├── manage.py                   # Django entry point
├── pyproject.toml              # CLI package definition (hatchling)
├── requirements.txt            # Web app runtime dependencies
├── requirements-dev.txt        # Dev-only dependencies (debug-toolbar, djlint)
├── docker-compose.yaml         # Services: postgres, django, webpack
├── Dockerfile / Dockerfile.prod
├── entrypoint.sh               # Runs manage.py runserver with local settings
│
├── pipes/                      # Django project apps
│   ├── settings/
│   │   ├── base.py             # Shared settings
│   │   ├── local.py            # Development overrides (DEBUG=True, debug-toolbar)
│   │   └── prod.py             # Production overrides
│   ├── urls.py                 # Root URL configuration
│   ├── base/                   # Shared abstract BaseModel, utils, validators
│   ├── account/                # Auth: login, logout, token, password change
│   ├── workspace/              # User workspace dashboard
│   ├── home/                   # Landing/home page
│   │
│   ├── project/                # Core: Project model, list/overview/timeline/pipeline views
│   ├── phase/                  # Project phase (schema defined; model stub)
│   ├── model/                  # Simulation model (schema defined; model stub)
│   ├── modelrun/               # Model run tracking
│   ├── cosimulation/           # Co-simulation definition
│   ├── cosimulationrun/        # Co-simulation run tracking
│   ├── handoff/                # Dataset handoff between models (schema defined; model stub)
│   ├── dataset/                # Dataset management
│   ├── task/                   # Task management
│   ├── team/                   # Team membership
│   ├── person/                 # Person/contact schema
│   ├── permission/             # Access roles, groups; `seedroles` management command
│   ├── source/                 # Source binding records
│   │
│   ├── configfile/             # Config file intake (TOML/JSON/YAML → project objects)
│   │   ├── apis/               # REST: ConfigFileCreateAPI, ConfigFileValidateAPI
│   │   ├── views/              # Web: ConfigFileCreateView
│   │   └── tests/              # APITestCase + fixture data (test-project.toml)
│   ├── diagram/                # DiagramSource model + ReactFlow editor view
│   │
│   ├── catalog/                # Catalog index view
│   ├── catalogproject/         # Catalog project entries
│   ├── catalogmodel/           # Catalog model entries
│   ├── catalogdataset/         # Catalog dataset entries
│   │
│   └── docs/                   # Wagtail CMS documentation pages (served at /docs/)
│
├── reactflow/                  # React/Webpack frontend (diagram editor)
│   ├── src/
│   │   ├── editor.js           # ReactFlow diagram editor entry point
│   │   └── index.js            # Secondary entry point
│   ├── webpack.config.js
│   └── package.json            # @xyflow/react, React 19, Webpack 5
│
├── cli/                        # Standalone CLI tool
│   ├── main.py                 # Click commands: login, logout, get, status
│   ├── auth.py                 # Token-based auth helpers
│   └── settings.py             # Local credential storage
│
├── static/                     # Project-level static files
│   ├── bundles/                # Webpack output (gitignored)
│   ├── images/                 # Logos and branding
│   └── vendor/                 # Vendored libraries (e.g. Font Awesome)
│
├── scripts/                    # Utility scripts (e.g. cleanup_migrations.py)
└── deployment/                 # Production deployment docs and config
```

All custom Django apps live under `pipes/` and are registered in `INSTALLED_APPS` as `pipes.<appname>`. Each app follows the standard layout: `models.py`, `views/`, `urls.py`, `templates/`, `migrations/`, and often `schemas/` (Pydantic) and `validator.py`.

**Settings hierarchy:** `pipes/settings/base.py` → `pipes/settings/local.py` (dev) / `pipes/settings/prod.py` (prod). The entrypoint uses `local` settings; always pass `--settings pipes.settings.local` when running management commands manually.

**BaseModel (`pipes/base/models.py`):** All domain models extend this abstract class. It auto-generates a short `public_id` (e.g., `P-abc123`) using a two-letter prefix defined by `BUILT_IN_PREFIX` in `pipes/base/utils.py`. The prefix scheme is how objects are typed at a glance.

**Metadata pattern:** Several models (e.g., `Project`) store structured data as a `JSONField` named `metadata`, validated on save against a Pydantic schema (`pipes/<app>/schemas/`). This keeps the DB schema flexible while enforcing structure in Python.

**Validators (`pipes/<app>/validator.py`):** Multi-step validators that compose sub-validators per domain object (project, phase, model, team). `ConfigValidator` in `configfile` orchestrates them all for TOML/JSON/YAML config file intake.

**Key domain apps:**
- `project` — top-level `Project` with Pydantic-validated metadata
- `phase`, `model`, `handoff`, `task` — sub-resources of a project (models currently commented-out/stub; schemas are defined)
- `cosimulation` / `cosimulationrun` — co-simulation orchestration
- `configfile` — intake of TOML/JSON/YAML config files that create/update project objects via REST API (`/api/config/create/`, `/api/config/validate/`)
- `diagram` — stores `DiagramSource` (JSON blob) for the ReactFlow editor
- `catalog` / `catalogmodel` / `catalogdataset` / `catalogproject` — read-only reference catalog entries
- `workspace` — user workspace/home views
- `permission`, `team`, `person`, `account` — access control and user management
- `docs` — Wagtail CMS pages (served at `/docs/`)

---
