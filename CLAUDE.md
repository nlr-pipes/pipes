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

```
pipes/
├── Dockerfile                  # Development container image
├── docker-compose.yaml         # Services: postgres, django, webpack
├── entrypoint.sh               # Runs manage.py runserver with local settings
├── manage.py                   # Django entry point
├── pyproject.toml              # CLI package definition (hatchling)
│
├── requirements/               # Layered pip requirements
│   ├── base.txt                # Shared runtime dependencies
│   ├── local.txt               # Dev-only additions (debug-toolbar, djlint)
│   └── production.txt          # Production-only additions
│
├── production/                 # Production container artefacts
│   ├── Dockerfile              # Production container image
│   └── entrypoint.sh           # Production entrypoint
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
│   │   └── production.py       # Production overrides
│   ├── urls.py                 # Root URL configuration
│   ├── swagger.py              # drf-spectacular customisation: allowlist preprocessing hook (catalog endpoints only), APIKeyAuthenticationExtension (HTTP Bearer), remove_cookie_auth postprocessing hook
│   │
│   ├── access/                 # RBAC: AccessGroup, GroupMembership, GroupResourceBinding; `sync_roles` command; access-left-sidebar.html
│   ├── accounts/               # User model, login/logout/register views, email backend, InternalAuthBackend + CognitoAuthBackend; Cognito views: CognitoRegisterView (sign_up), CognitoRegisterConfirmView (confirm_sign_up + resend), CognitoPasswordChangeView, CognitoLogoutView, CognitoForgotPasswordView (forgot_password), CognitoResetPasswordConfirmView (confirm_forgot_password + resend); PasswordResetView/PasswordResetDoneView/PasswordResetConfirmView/PasswordResetCompleteView (Django built-in password reset, uidb64+token email link); "Forgot password?" link on login page; URL router functions dispatch to Cognito or Django view based on PIPES_AUTH_BACKEND at request time
│   ├── assistant/              # AI assistant: WebSocket consumer, LangChain agent, RBAC-scoped tools
│   │   ├── backends/           # LLM backend factory (PIPES_ASSISTANT_BACKEND); azure_openai.py
│   │   ├── consumers.py        # ChatbotWebsocketConsumer (AsyncWebsocketConsumer, LangChain 1.3 streaming)
│   │   ├── views.py            # ChatbotView (TemplateView)
│   │   ├── static/css/         # assistant.css (FAB, panel, message layout, thinking dots, resize handle)
│   │   ├── templates/          # chatbot.html
│   │   ├── tests/              # test_backends.py, test_tools.py, test_consumer.py
│   │   ├── tools/              # myspace.py (search_projects, get_project_detail, get_project_run_detail, get_model_detail), catalog.py, docs.py, config.py (search_config_records)
│   │   └── urls.py             # HTTP URL patterns
│   ├── catalog/                # CatalogItem (no status field) + Catalog + CatalogGroup + CatalogUngroupedScope (bindable per-catalog "Ungrouped Items" curation scope, ADR 0022) + CatalogCurationItem (sole source of per-catalog curation status: uncurated/in_curation/curated, ADR 0020) models; CatalogView at /catalog/; CatalogListView at /catalogs/; CatalogItemEditView (metadata-only) at /catalog/models/<pk>/edit/ and /catalog/datasets/<pk>/edit/; CatalogItemCurateView at /catalogs/<catalog_pk>/items/<pk>/curate/ (scope resolved per item: catalog-wide, CatalogGroup, or Ungrouped; also edits EntityVersion.metadata via the same schema-driven form as CatalogItemEditView, saved together with status/note); CatalogCurationView at /catalogs/<pk>/curation/ (per-CatalogGroup + Ungrouped sections, each independently gated; per-section access area renders inline via partials/curation-section-access.html, no modal, ADR 0022 — visible read-only to a non-admin scoped curator too); unified collaborator management (ADR 0021) on Catalog/CatalogGroup via CatalogCollaboratorCreateView (POST /catalogs/<pk>/access/create/) + CatalogCollaboratorMemberView (POST /catalogs/<pk>/access/<gid>/members/add/, .../members/<uid>/remove/, .../members/<uid>/role/) for a Catalog, CatalogGroupCollaboratorCreateView (POST /catalogs/<pk>/groups/<cgid>/access/create/) + CatalogGroupCollaboratorMemberView (same members/add|<uid>/remove|<uid>/role/ suffixes under /catalogs/<pk>/groups/<cgid>/access/<gid>/) for a CatalogGroup, and CatalogUngroupedCollaboratorCreateView/CatalogUngroupedCollaboratorMemberView + CatalogUngroupedAccessGroupAddView/RevokeView (POST /catalogs/<pk>/ungrouped/access/..., ADR 0022) for the Ungrouped scope, rendering partials/collaborators.html (dispatcher → collaborators-unified.html for Catalog/CatalogGroup, collaborators-simple.html for Entity/ConfigRecord) or, inline from the Curation page, partials/curation-section-access.html + partials/group-membership-panel.html; CatalogCommentAddView/EditView/DeleteView; "Notify Curators via Email" curator notification on the curation page (ADR 0024, `pipes/catalog/notify.py`, `CatalogNotifyCuratorsPreviewView`/`CatalogNotifyCuratorsSendView`); public-approval confirmation email (ADR 0023 addendum, `pipes/catalog/public_approval_email.py:send_public_approval_email`) fired from `CatalogItemCurateView.post()` on a successful `approved_public=True` save; anonymous public access to `CatalogListView`/`CatalogBrowseView`/`CatalogModelDetailView`/`CatalogDatasetDetailView` for curated-AND-`approved_public` items in public Catalogs (ADR 0025, `require_approved_public` param on `get_visible_catalog_items`), rendered via each view's existing template branching to a narrow sidebar-free `is_public_view` layout (catalog list: full-width row-per-catalog) with per-item family-aware kind labels (`pipes/catalog/templatetags/catalog_tags.py:item_kind_label`) and, on item detail pages, a "← Back to Catalog" link/button plus the catalog + `CatalogGroup` name; catalog.css; catalog-list.html; catalog-item-edit.html; catalog-item-curate.html; catalog-curation.html; catalog-left-sidebar.html
│   │   ├── apis/               # REST API views: CatalogListAPI, CatalogDetailAPI, CatalogItemListAPI, CatalogItemDetailAPI, CatalogItemsAPI (CatalogGroupsAPI disabled — no use case yet)
│   │   ├── serializers.py      # DRF serializers for catalog API (CatalogListSerializer, CatalogDetailSerializer, CatalogGroupSerializer, CatalogItemSlimSerializer, CatalogItemFullSerializer)
│   ├── comments/               # Generic Comment model; CommentPanelMixin + base Add/Edit/Delete views
│   │   ├── migrations/         # 0001_initial, 0002_comment_updated_at
│   │   ├── static/
│   │   │   ├── css/comments.css   # shared comment styles (quote-btn, body rendering, edit toggle)
│   │   │   └── js/comments.js     # initComments(), renderCommentBodies(), edit toggle, quote-reply
│   │   ├── templates/comments/
│   │   │   └── _panel.html     # shared panel partial used by config and catalog surfaces
│   │   ├── tests/              # test_comment_edit.py — edit + IDOR regression tests
│   │   └── views.py            # CommentPanelMixin, CommentAddBaseView, CommentEditBaseView, CommentDeleteBaseView
│   ├── config/                 # ConfigRecord model; TOML/JSON/YAML intake; state machine (DRAFT→VALIDATED→SUBMITTED)
│   │   ├── apis/               # REST: ConfigSubmitAPI, ConfigValidateAPI
│   │   ├── templatetags/       # config_tags.py — kind_label filter
│   │   ├── tests/              # APITestCase + fixture data (test-project.toml)
│   │   └── views/              # Web: ConfigRecordCreateView (create-only), ConfigRecordUpdateView (edit/validate/submit), ConfigRecordListView, access group views
│   ├── diagram/                # DiagramRecord model + ReactFlow editor view
│   │   ├── templates/          # diagram-create.html
│   │   └── views/              # DiagramRecordCreateView
│   ├── docs/                   # Wagtail CMS docs (served at /docs/); HomeDoc/FullDoc/SideDoc/SchemaDoc page types; ContentBlock StreamField; docs.css shared stylesheet; registry.py auto-discovers Pydantic models (is_top_level); ViewSideDocBinding maps URL name/path → SideDoc; side_doc_context processor; highlight.js code blocks (atom-one-light, #f6f8fa bg) via wagtailcodeblock template override (resolved via TEMPLATES['DIRS']); right sidebar hidden on all doc pages; unauthenticated layout: narrow container + inline .docs-inline-sidebar; ViewSideDocBinding in Django Admin; inline superuser sidebar management via HTMX; superuser admin areas in .docs-admin-panel; schema field table uses flat <tr> rows for nested fields with left-rail indent
│   ├── domain/                 # Entity, EntityVersion, EntityRelationship models + domain DB layer
│   │   └── static/css/         # domain.css
│   ├── family/                 # Family + FamilyKind DB models; family contrib packages; SetFamilyView
│   │   ├── common/             # Shared base schemas and validators
│   │   ├── contrib/
│   ├── registry.json           # single registry listing ALL families as a JSON array
│   │   │   ├── default/        # PIPES built-in family: schemas/, validators/
│   │   │   └── ifac/           # IFAC contrib family: schemas/, validators/ (catalog_model label="Tool"/plural="Tools"; catalog_dataset label="Dataset")
│   │   ├── management/commands/  # sync_families
│   │   ├── templates/partials/ # partial templates
│   │   ├── tests/              # test_base_validator.py, test_context_processor.py, test_default_validator.py, test_set_family_view.py, test_sync_families.py
│   │   ├── views/              # SetFamilyView only
│   │   └── utils.py            # get_validator_class(family), get_kind_label(family, kind) — dynamic validator loading via Family.validator
│   ├── home/                   # Landing/home page; `HomeView` (redirects authenticated users to `myspace`), `DatabaseTermsView` (`/database-terms/`, `database_terms`), `AssistantTermsView` (`/assistant-terms/`, `assistant_terms`) — all plain `TemplateView`s with `left_sidebar_hidden`/`right_sidebar_hidden` context; templates `home.html`, `database-terms.html`, `assistant-terms.html`; both terms pages linked from `base.html`'s footer `.footer-top-links` bar (left-aligned, above `.footer-top`); shared JS in static/js/: base.js (HTMX CSRF + marked init), left-sidebar.js (toggle + sortable docs menu), right-sidebar.js (toggle/resize/responsive collapse), assistant.js (FAB positioning + panel resize/geometry persistence); left sidebar header has fa-bars (pinned left, always visible, toggles) + fa-angles-left (far right, expanded only, collapses); right sidebar header has fa-angles-right (far left, expanded only, collapses) + fa-circle-question (pinned right via position:absolute, always visible, toggles)
│   └── myspace/                # User personal dashboard; all project views, APIs, and templates
│       ├── apis/               # PipelineLoadAPI, PipelineSaveAPI, PipelineMetadataAPI, ProjectRunLoadAPI, ProjectRunSaveAPI
│       ├── static/css/         # myspace.css (includes .k-detail-table rules)
│       ├── templates/          # myspace.html, myspace-left-sidebar.html, project-list.html, project-overview.html, project-pipeline.html, project-run-list.html, project-run-detail.html, project-timeline.html, project-milestone-list.html, project-team-list.html, project-team-detail.html, project-model-list.html, project-model-detail.html, project-model-run-detail.html, project-access-groups.html, project-access-roles.html, project-left-sidebar.html, project-dataset-list.html, project-dataset-detail.html, project-task-list.html, project-task-detail.html
│       ├── tests/              # test_project_list_view.py, test_project_overview_view.py, test_project_milestone_list_view.py, test_project_run_list_view.py, test_project_run_viewer.py, test_project_team_list_view.py, test_project_team_detail_view.py, test_project_model_list_view.py, test_project_model_detail_view.py, test_project_model_run_views.py, test_project_task_views.py, test_project_dataset_views.py, test_project_delete_view.py, test_entity_access_group_views.py, test_entity_pipeline_timeline_views.py, test_pipeline_api.py
│       └── views/              # MyspaceView, ProjectListView, ProjectOverviewView, ProjectPipelineView, ProjectRunListView, ProjectRunDetailView, ProjectRunDeleteView, ProjectTimelineView, ProjectMilestoneListView, ProjectTeamListView, ProjectTeamDetailView, ProjectModelListView, ProjectModelDetailView, ProjectModelRunDetailView, ProjectModelRunDeleteView, ProjectDatasetListView, ProjectDatasetDetailView, ProjectDatasetDeleteView, ProjectTaskListView, ProjectTaskDetailView, ProjectTaskDeleteView, ProjectAccessGroupListView, ProjectAccessRoleListView, ProjectDeleteView, ProjectModelDeleteView
│
├── reactflow/                  # React/Webpack frontend (diagram editor + pipeline viewers)
│   ├── src/
│   │   ├── editor.jsx                    # ReactFlow diagram editor entry point
│   │   ├── index.jsx                     # Secondary entry point
│   │   ├── common/                       # Shared components imported by both viewer bundles
│   │   │   ├── AttributePanel.jsx        # Handles node + edge selection; defaults to root entity metadata when nothing selected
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
├── example-data/               # Sample configs by entity kind: projects/, project-runs/, models/, model-runs/, datasets/, tasks/, catalog-models/, catalog-datasets/ (catalog-models/ and catalog-datasets/ include both default-family and `_ifac` suffixed IFAC-family variants — IFAC validates catalog_model against ToolSchema and catalog_dataset against the IFAC CatalogDatasetSchema, both stricter than the default family's schemas)
├── scripts/                    # Utility scripts (e.g. cleanup_migrations.py)
│
└── static/                     # Project-level static files
    ├── bundles/                # Webpack output (gitignored)
    ├── images/                 # Logos and branding
    └── vendor/                 # Vendored libraries (e.g. Font Awesome, Frappe Gantt)
```

For module details of the modules, please read @docs/claude/02-project-modules.md

---

## 3. Architecture

Django + PostgreSQL backend with three client interfaces: REST API (DRF + drf-spectacular), server-rendered web (Django templates + Alpine.js + HTMX), and a Click-based CLI. The diagram editor and pipeline viewers are React/ReactFlow islands bundled via Webpack.

- **Auth:** `pipes/accounts` — Django or AWS Cognito backend, selected via `PIPES_AUTH_BACKEND` env var.
- **AuthZ:** RBAC — four roles (Viewer/Contributor/Editor/Admin) assigned via `GroupMembership`; access scoped through `GroupResourceBinding`. Most deletes require Admin (level 4); task deletes require Editor (level 3).
- **Frontend:** Django templates extend `base.html` (three-column layout). Alpine.js for inline reactivity; HTMX for partial updates. Three Webpack bundles: diagram editor, project pipeline viewer, project-run pipeline viewer.
- **REST API:** all endpoints under `/api/`; API views in `pipes/<app>/apis/`; web views in `pipes/<app>/views/`.
- **CMS Docs:** Wagtail served at `/docs/` — four page types (`HomeDoc`, `FullDoc`, `SideDoc`, `SchemaDoc`).
- **CLI:** `nlr-pipes` package, entry point `pipes`, authenticates via API token.

For full details see @docs/claude/03-architecture.md.

---

## 4. Architecture Decision Records (ADRs)


All significant architectural and application design decisions are captured as ADRs in `docs/ADRs/`.
ADRs are the authoritative record of why the system is designed the way it is. Consult the
relevant ADRs when brainstorming or before making any changes to the codebase, and document new decisions as ADRs before implementation begins.

After an ADR file is created or renamed, update the table in the following markdown file below.

@docs/claude/04-adrs-table.md

---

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

---

## 7. Automated Testing

This project using `docker-compose` with `postgres`, `app`, and `webapp` containers for local development.

If you need to run Django test cases, please use `docker compose exec app python manage.py test <test-paths> --settings pipes.settings.local` command to run tests.

DO NOT use any other virtual environment like `.venv`, or ones created from `pyenv`.
