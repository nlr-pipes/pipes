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
│   ├── common/                 # Shared utils, validators, base.html Django template
│   ├── account/                # Auth: login, logout, token, password change
│   ├── access/                 # Access roles, groups; `initroles` management command; access-left-sidebar.html
│   ├── workspace/              # User workspace dashboard
│   ├── home/                   # Landing/home page
│   │
│   ├── project/                # Core: Project model, SourceBinding model; static/css/project.css
│   ├── phase/                  # Project phase (schema defined; model stub)
│   ├── model/                  # Simulation model (schema defined; model stub)
│   ├── modelrun/               # Model run tracking
│   ├── cosimulation/           # Co-simulation definition
│   ├── cosimulationrun/        # Co-simulation run tracking
│   ├── handoff/                # Dataset handoff between models (schema defined; model stub)
│   ├── dataset/                # Dataset management
│   ├── task/                   # Task management
│   ├── team/                   # Team membership
│   ├── configloader/           # Config file intake (TOML/JSON/YAML → project objects)
│   │   ├── apis/               # REST: ConfigSubmitAPI, ConfigValidateAPI
│   │   ├── views/              # Web: ConfigFileCreateView
│   │   └── tests/              # APITestCase + fixture data (test-project.toml)
│   ├── diagrambuilder/         # DiagramRecord model + ReactFlow editor view
│   ├── intake/                 # IntakeRecord provenance; ValidatorEntry + ConfigTemplate models
│   │   ├── management/commands/  # sync_validators, sync_templates
│   │   ├── views/              # ValidatorListView, TemplateListView, SkeletonView
│   │   └── contrib/            # plain Python package — validator families (not a Django app)
│   │       ├── default/        # PIPES built-in: schemas/ + validators/ + DefaultValidator.py
│   │       └── <name>/         # contrib families: same structure, own registry.json
│   │
│   ├── catalog/                # Catalog index view
│   ├── catalogproject/         # Catalog project entries
│   ├── catalogmodel/           # Catalog model entries
│   ├── catalogdataset/         # Catalog dataset entries
│   │
│   └── documentation/                   # Wagtail CMS documentation pages (served at /documentation/)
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

**Metadata pattern:** Several models (e.g., `Project`) store structured data as a `JSONField` named `metadata`, validated on save against a Pydantic schema (`pipes/<app>/schemas/`). This keeps the DB schema flexible while enforcing structure in Python.

**Validators (`pipes/intake/contrib/<family>/validators/`):** All Pydantic schemas and entity-level validators live in `pipes/intake/contrib/`, not in domain apps. Domain apps (`project`, `phase`, `model`, etc.) are thin — Django ORM model + migrations + views + templates only. `pipes/intake/contrib/default/` is the PIPES built-in family. Contrib families (e.g. `ifac`) are sibling directories with the same structure. `configloader` dispatches validation via `run_validation()` which loads the right top-level validator class from `intake.ValidatorEntry` at runtime.

**Key domain apps:**
- `project` — top-level `Project` with Pydantic-validated metadata
- `phase`, `model`, `handoff`, `task` — sub-resources of a project (models currently commented-out/stub; schemas are defined)
- `cosimulation` / `cosimulationrun` — co-simulation orchestration
- `configloader` — intake of TOML/JSON/YAML config files that create/update project objects via REST API (`/api/configloader/create/`, `/api/configloader/validate/`)
- `intake` — `IntakeRecord` provenance; `ValidatorEntry` + `ConfigTemplate` DB models; `contrib/` package housing all Pydantic schemas and validators (see ADR 0006)
- `domain` — `Entity`, `EntityVersion`, `EntityRelationship` models; pure data layer (no views, no templates); single source of truth for all domain data regardless of family; `Entity.family` + `Entity.kind` drive schema/validator lookup in `intake/contrib`; DAG traversal via PostgreSQL recursive CTEs; both `configloader` and `diagrambuilder` depend on it (see ADR 0007)
- `catalog` — `CatalogEntry` model: versioned, immutable snapshots of a specific `EntityVersion` at publication time; replaces `catalogproject`, `catalogmodel`, `catalogdataset` apps (see ADR 0007)
- `diagrambuilder` — stores `DiagramRecord` (JSON blob) for the ReactFlow editor
- `catalog` / `catalogmodel` / `catalogdataset` / `catalogproject` — read-only reference catalog entries
- `workspace` — user workspace/home views
- `access`, `team`, `account` — access control and user management
- `documentation` — Wagtail CMS pages (served at `/documentation/`)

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

This Django app `pipes/account` contains authentication and authorization codebase.

There are multiple auth backends integrated in this application, including

* Django's default auth backend - `DJANGO`
* Amazon Cognito auth backend - `COGNITO`

There is an environment variable `PIPES_AUTH_BACKEND` value to set the auth backend for auth, by default, it's `DJANGO`.


### 2.2 Authorization

This Django app `pipes/account` contains authentication and authorization codebase.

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


### 2.3 Documentation (Docs)

PIPES ships its own documentation system built on Wagtail CMS, served under `/documentation/`. Content is authored in the Wagtail admin at `/wagtialadmin/` and stored as `StreamField` rich text — no static site generator or separate deployment needed.

There are four Wagtail page types, each with a distinct purpose:

| Page Type   | Template                     | Description                                                                     |
|-------------|------------------------------|---------------------------------------------------------------------------------|
| `HomeDoc`   | `home-doc-page.html`         | Landing page for the documentation section. Max one instance.                   |
| `FullDoc`   | `full-doc-page.html`         | Standalone full-page documentation article, linked from the documentation menu. |
| `SideDoc`   | `side-doc-page.html`         | Embedded in the right sidebar of Django app pages as contextual help.           |
| `SchemaDoc` | `schema-doc-index-page.html` | Auto-generated schema reference pages. Max one instance, routable sub-paths.    |

**Docs navigation** is managed via the `DocsMenu` snippet (editable in Wagtail admin). Each `DocsMenuItem` links to a `FullDoc` page and is rendered in the left sidebar of the documentation section.

**Schema documentation** (`SchemaDoc`) is a special routable page that introspects registered Pydantic models and renders their fields, types, and defaults as a table. Schemas are registered in `pipes/documentation/registry.py`:

```python
# pipes/documentation/registry.py
SCHEMA_REGISTRY = {
    'project': {'pydantic_model': ProjectSchema, ...},
    'phase':   {'pydantic_model': PhaseSchema,   ...},
}
```

Adding an entry to `SCHEMA_REGISTRY` and adding a `@path(...)` route on `SchemaDoc` exposes a new schema reference page at `/documentation/<schema_name>/`.


### 2.4 REST API

APIs are built with Django REST Framework (DRF) and documented via `drf-spectacular`. All API endpoints are prefixed with `/api/`.

| URL                       | Description                              |
|---------------------------|------------------------------------------|
| `/api/schema/`            | OpenAPI schema (machine-readable)        |
| `/api/documentation/`     | ReDoc interactive API documentation      |
| `/api/configloader/create`  | Create project objects from a config file |
| `/api/configloader/validate/` | Validate a config file (TOML/JSON/YAML) without persisting |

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

A standalone React app using `@xyflow/react` (v12), bundled with Webpack. Entry points are `editor.js` and `index.js`. The bundle is served as a Django static file consumed by templates in `pipes/diagrambuilder/`.

The diagram editor (`pipes/diagrambuilder/`) uses React via the `@xyflow/react` library. This is the only part of the UI built as a compiled React app. The source lives in `reactflow/src/` and is bundled by Webpack into `static/bundles/reactflow.js`. Django templates load this bundle as a static file:

```
reactflow/src/editor.js   →   Webpack   →   static/bundles/reactflow.js
                                               ↓
                               pipes/diagrambuilder/templates/diagram-create.html
```

The Webpack `watch` mode runs automatically via the `webpack` Docker service during development. Bundles are output to `reactflow/dist/`, which is volume-mounted to `static/bundles/`.

#### Top Navigation (authenticated)

The authenticated top nav bar (inside `base.html`) has two groups:

| Side | Links |
|------|-------|
| Left | Workspace · Catalog · **Settings** · \| · Documentation |
| Right | User name (account detail) · Logout |

**Settings** (`fa-gear`) links to `access_group_list` and is the entry point to the access
management section. Each section of the app has its own left sidebar template:

| Section | Sidebar template |
|---------|-----------------|
| Workspace (projects, sources) | `workspace-left-sidebar.html` |
| Project sub-pages | `project-left-sidebar.html` |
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
| 0003 | `docs/ADRs/0003-user-authorization.md` | RBAC design — role at the membership level, `AccessGroup`, `GroupMembership`, `GroupResourceBinding`, `UserResourceBinding`, effective role resolution; Settings nav, access-left-sidebar, My Groups listing (all member groups, Manage button gated on Admin role), breadcrumb conventions |
| 0004 | `docs/ADRs/0004-config-intake.md` | Config intake via `configloader` — `ConfigRecord` state machine, save/submit contract, `IntakeRecord` provenance in `pipes/intake`, RBAC on `ConfigRecord`, UI/API design |
| 0005 | `docs/ADRs/0005-project-app.md` | Project app — post-submission ingestion flow, project listing page (search, pagination, RBAC filter), project overview page (single info table, inline status badges, collaborators card, HTMX access modal) |
| 0006 | `docs/ADRs/0006-validator-registry.md` | Validator registry in `pipes/intake` — `ValidatorEntry` + `ConfigTemplate` models; `contrib/` namespace for schema and validator families; `sync_validators` + `sync_templates` commands; `pipes/registry` app removed |
| 0007 | `docs/ADRs/0007-entity-graph.md` | Domain entity graph in `pipes/domain` — `Entity` + `EntityVersion` + `EntityRelationship`; `Entity.family` + `Entity.kind` drive schema/validator lookup; DAG traversal via PostgreSQL CTEs; config and diagram as dual interfaces; `DiagramRecord` stores layout only; `CatalogEntry` links to `EntityVersion`; phased migration from per-concept domain apps |


## 5. Agent Skills

This project uses [Superpowers](https://github.com/obra/superpowers) for AI-assisted development.
Please refer to its Github resources to apply latest skills.

Before implementing any feature or making changes to the domain model, authentication, or
authorization, read the relevant ADRs in `docs/ADRs/` (listed in § 4 above).


## 6. Automated Testing

This project using `docker-compose` with `postgres`, `app`, and `webapp` containers for local development.

If you need to run Django test cases, please use `docker compose exec app python manage.py test <test-paths> --settings pipes.settings.local` command to run tests.

DO NOT use any other virtual environment like `.venv`, or ones created from `pyenv`.

