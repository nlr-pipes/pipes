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


## 4. Agent skills

PIPES uses three complementary agent skill layers. Each has a distinct role; together they cover the full
feature lifecycle from idea to merged code.

| Layer | Tool | Role |
|-------|------|------|
| Planning | [OpenSpec](https://github.com/fission-ai/openspec) | Structures feature proposals, spec deltas, design decisions, and task breakdowns before any code is written |
| Execution | [Superpowers](https://github.com/obra/superpowers) | Enforces TDD (RED-GREEN-REFACTOR), systematic debugging, and structured code review during implementation |
| Engineering | [mattpocock/skills](https://github.com/mattpocock/skills) | Issue triage, PRD authoring, architecture review, domain documentation, and QA |

### Workflow

A typical feature flows through all three layers in order:

1. **Spec** (`/openspec`) — Draft the feature proposal. Agree on scope and acceptance criteria before writing code.
2. **Triage/PRD** (`/to-prd`, `/to-issues`) — Decompose the spec into a PRD and implementation issues in `.scratch/<feature>/`.
3. **Implement** (`/superpowers:tdd`) — Work through issues RED-GREEN-REFACTOR. Read the active OpenSpec change for context.
4. **Review** (`/zoom-out`, `/improve-codebase-architecture`) — Spot drift and architectural concerns after implementation.
5. **Archive** — Move the completed OpenSpec change to `openspec/changes/archive/` and mark its tasks done.

### File locations

| Artifact | Path |
|----------|------|
| Active OpenSpec changes | `./openspec/changes/` |
| Archived OpenSpec changes | `./openspec/changes/archive/` |
| Superpowers plans | `./superpowers/plans/` |
| Issues and PRDs | `.scratch/<feature-slug>/` |
| Domain glossary | `CONTEXT.md` (repo root) |
| Architecture decisions | `docs/adr/` |

### Rules

- When running any `/superpowers:` command, read the active OpenSpec changes for context first.
- When a `/superpowers:` command completes an OpenSpec task, mark that task done in the spec file.
- When running `/to-issues` or `/triage`, follow the conventions in `docs/agents/issue-tracker.md` and `docs/agents/triage-labels.md`.
- When running architecture or domain skills (`/improve-codebase-architecture`, `/grill-with-docs`, `/diagnose`), follow `docs/agents/domain.md`.
- Superpowers plans live in `./superpowers/plans/` — all `/superpowers:` commands read and write there.


## Domain Design

> **Note:** "PIPES project" (lowercase) refers to the full set of entities together created in PIPES system, not just the `Project` entity.

### Concepts & Entities

| Entity | Description | Catalog Counterpart |
|--------|-------------|-------------------|
| `Source` | Project config file (JSON, TOML, or YAML) — one of two ingestion paths | — |
| `Diagram` | ReactFlow diagram drawn by user — second ingestion path via drag-and-drop | — |
| `Project` | Top organizing entity of a PIPES project; carries a full hierarchy | `CatalogProject` |
| `Phase` | Subdivision of a Project; one default Phase is created with each Project | — |
| `Model` | Simulation model configured under a Phase | `CatalogModel` |
| `Cosimulation` | Multi-model scenario grouping Models with execution dependencies | — |
| `ModelRun` | Execution record of a given Model | — |
| `CosimulationRun` | Execution record of a given Cosimulation | — |
| `Dataset` | Output produced by a ModelRun | `CatalogDataset` |
| `Task` | Operation defined on one or more Datasets (transform, visualize, QA) | — |
| `Person` | Person info sourced from a config file; may not be a registered User | — |
| `Team` | Team info sourced from a config file | — |
| `User` | Django user registered via the web interface | — |
| `Organization` | Group of Users under an org unit | — |
| `AccessRole` | Permission level a User holds within an AccessGroup | — |
| `AccessGroup` | Group bound to resources; controls access via roles | — |

Catalog entities (`CatalogProject`, `CatalogModel`, `CatalogDataset`) are user-submitted, flat reference records — they carry a subset of their live counterpart's attributes and have no downstream hierarchy. They are kept as separate Django apps because their schema shape is fundamentally different from the live entities. Creators control visibility (public or private). Importing copies the catalog record's attributes into the live entity as a one-time snapshot; the two records are independent after that.

### Topology & Relationships

| From | Cardinality | To | Notes |
|------|-------------|-----|-------|
| `User` | 1 → 1+ | `Project` | User owns one or more Projects |
| `User` | ingest via | `Source` or `Diagram` | Two paths to create a Project |
| `User` | many ↔ many | `Organization` | |
| `User` | many ↔ many | `Team` | |
| `User` | holds role in | `AccessGroup` | Role determines permissions (see Authorization) |
| `AccessGroup` | 1 → 1+ | `Project` | One AccessGroup may be bound to multiple Projects |
| `Project` | 1 → 1+ | `Phase` | One default Phase created on Project creation |
| `Phase` | 1 → 1+ | `Model` | |
| `Cosimulation` | 1 → 1+ | `Model` | Groups Models with execution dependencies |
| `Cosimulation` | 1 → 1+ | `CosimulationRun` | |
| `Model` | 1 → 1+ | `ModelRun` | |
| `ModelRun` | 1 → 0+ | `Dataset` | May also produce a set of parameters |
| `Task` | operates on | `Dataset` | Task types: transform, visualize, QA |
| `CatalogProject` | importable into | `Project` | |
| `CatalogModel` | importable into | `Model` | |
| `CatalogDataset` | importable into | `Dataset` | |

### Domain Layers

**User Interaction** — Web (Django templates), REST API, CLI
- Config file ingestion (JSON, TOML, or YAML)
- ReactFlow diagram editing (drag-and-drop project creation)
- Web UI via Django templates and REST API
- CLI via REST API

**Application Backend** — Django
- Authentication and authorization
- Input validation via Pydantic v2 schemas
- ReactFlow JSON serialization and validation before save
- Business logic validation (e.g. ModelRun dates must fall within the parent Model's date range)
- EventBus for event-driven features *(planned)*

**Data Storage** — PostgreSQL
- Validated domain data persisted in Django `JSONField`
- Each record carries a `schema_version` field used to route to the correct Pydantic schema class during validation and migration

PIPES does not execute models or interact with external tools. Modelers run their models in their own environments and report results (ModelRuns, Datasets) back to PIPES as metadata records.

### Public Identifier

For the entities within the application, I don't want to use default Django `id`, as it's not user friendly. Instead,
I want to use a short unique id as the public id generated by using utility function below:

```python
class BUILT_IN_PREFIX:
    # Source objects
    CONFIG_SOURCE     = "CS"   # Config source
    DIAGRAM_SOURCE    = "DS"   # Diagram source
    SOURCE_BINDING    = "SB"   # Source binding

    # Catalog objects
    CATALOG_PROJECT   = "CP"  # Catalog project
    CATALOG_MODEL     = "CM"  # Catalog model
    CATALOG_DATASET   = "CD"  # Catalog dataset

    # Project objects
    PROJECT           = "P"   # Project
    PHASE             = "p"   # Phase
    MODEL             = "M"   # Model
    MODEL_RUN         = "m"   # Model run
    COSIMULATION      = "C"   # Co-simulation
    COSIMULATION_RUN  = "c"   # Co-simulation run
    HANDOFF           = "H"   # Handoff
    DATASET           = "D"   # Dataset
    TEAM              = "T"   # Team
    TASK              = "t"   # Task
    USER              = "U"   # User

    # Access objects
    ACCESS_GROUP      = "AG"  # Access group
    ACCESS_ROLE       = "AR"  # Access role
    GROUP_BINDING     = "GB"  # Group binding
    GROUP_MEMBERSHIP  = "GM"  # Group membership

    # Other objects
    ACCOUNT           = "A"   # Account
    ORGANIZATION      = "O"   # Organization


def generate_object_public_id(prefix):
    """Generates a unique object ID with the given prefix."""
    length = 6

    # Generate 6 random characters from a-zA-Z0-9
    chars = ''.join(random.choices(string.ascii_letters + string.digits, k=length))

    return f"{prefix}-{chars}"
```
