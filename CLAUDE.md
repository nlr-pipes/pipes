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
├── deployment/                 # Self-hosting guides for client infrastructure
│   ├── README.md               # Index: source code, architecture diagram, infrastructure requirements, host planning + sizing, first deployment (6 steps incl. go-live checklist), after go-live
│   ├── host/                   # container.md (image, Compose, K8s/ECS) · server.md (venv, systemd)
│   ├── database.md · storage.md · authentication.md · email.md   # per-component guides
│   ├── ai-assistant.md · network.md · secrets.md               # secrets.md = full env var reference
│   └── operations.md           # after go-live: start-up commands, upgrades, rollback, backups, monitoring
│
├── docs/
│   ├── ADRs/                   # Architecture Decision Records (index in docs/claude/04-adrs-table.md)
│   ├── claude/                 # Module and architecture details read by CLAUDE.md
│   ├── wagtail/                # User docs as Markdown (home-doc.md, full-docs/, side-docs/); loaded by `manage.py load_docs` (run create-missing-only by production/entrypoint.sh on every start; `--update` to overwrite changed pages); README.md indexes pages + SideDoc URL bindings
│   ├── policies/update/        # Team drafts of the update policies (project.md, project-run.md, model.md, model-run.md, dataset.md, task.md, fields.md, metadata-types.md) and UpdateFields.json (field types; checked by pipes/family/tests/test_field_types.py, ADR 0038)
│   └── superpowers/            # Design specs and implementation plans
│
├── pipes/                      # Django project package
│   ├── settings/
│   │   ├── base.py             # Shared settings
│   │   ├── local.py            # Development overrides (DEBUG=True, debug-toolbar)
│   │   └── production.py       # Production overrides
│   ├── urls.py                 # Root URL configuration
│   ├── middleware.py           # DisableOptionsMiddleware (405 for OPTIONS), HealthCheckMiddleware (serves GET/HEAD `/health/` before the ALLOWED_HOSTS check and the HTTPS redirect; first in MIDDLEWARE)
│   ├── health.py               # `health_check` view (database ping)
│   ├── swagger.py              # drf-spectacular customisation: allowlist preprocessing hook (catalog endpoints only), APIKeyAuthenticationExtension (HTTP Bearer), remove_cookie_auth postprocessing hook
│   │
│   ├── access/                 # RBAC: AccessGroup, GroupMembership, GroupResourceBinding; sync_roles command
│   ├── accounts/               # User model; InternalAuthBackend + CognitoAuthBackend; login/register/password-reset views
│   ├── assistant/              # AI assistant: WebSocket consumer, LangChain agent, RBAC-scoped read-only tools
│   │   ├── llm/                # LLM backend factory (PIPES_ASSISTANT_BACKEND)
│   │   ├── consumer.py         # ChatbotWebsocketConsumer
│   │   ├── helpers/            # scope.py (the access scope every tool reads through), format.py (link, metadata text, output cap), docs search lives in `pipes/docs/helpers/search.py`
│   │   ├── prompt.py           # system prompt
│   │   ├── views.py            # ChatbotView
│   │   ├── static/css/         # assistant.css
│   │   ├── templates/          # chatbot.html
│   │   ├── tests/              # test_llm.py, test_tools.py, test_consumer.py
│   │   ├── tools/              # project.py, catalog.py, docs.py, config.py
│   │   └── urls.py             # HTTP URL patterns
│   ├── catalog/                # Catalog/CatalogGroup/CatalogUngroupedScope/CatalogItem models (one CatalogItem per catalog+entity, with live/pending metadata); visibility, curation lifecycle, collaborator mgmt; per-catalog Examples browser (see ADRs 0012, 0016, 0019-0029, 0040; logos in the `catalog_logos` storage alias, Pillow)
│   │   ├── apis/               # Read-only catalog REST endpoints (ADR 0019)
│   │   ├── helpers/            # visibility.py, lifecycle.py, item_access.py, fingerprint.py, metadata_diff.py, metadata_submission.py, list_entries.py, utils.py, config_intake.py, logo.py (logo download/validation, `catalog_logos` storage helpers) — see §8
│   │   ├── migrations/helpers/ # per_catalog_items.py — one-time split used by migration 0003
│   │   ├── views/              # Catalog*/CatalogItemDetailView, CatalogItemActionView, CatalogItemLogoView (direct item logo edit, ADR 0040), CatalogMasterLogoView (master logo, ADR 0040), CatalogItemAddView/RemoveView/RestoreView/MoveGroupView, CatalogLogoView (catalog/group logos, ADR 0040), CatalogMaster{Detail,Edit,Delete,SubmitToCatalog}View, CatalogLegacyRedirectView, list/browse/examples/manage views
│   │   ├── static/css/         # catalog.css (incl. `.catalog-logo-img`)
│   │   └── serializers.py      # DRF serializers for catalog API (incl. `logo`)
│   ├── comments/               # Generic Comment model; CommentPanelMixin + base Add/Edit/Delete views, shared across config/catalog
│   │   ├── migrations/         # 0001_initial, 0002_comment_updated_at
│   │   ├── static/css/         # comments.css
│   │   ├── static/js/          # comments.js
│   │   ├── templates/comments/ # _panel.html — shared panel partial
│   │   ├── tests/              # test_comment_edit.py — edit + IDOR regression tests
│   │   └── views.py            # CommentPanelMixin, CommentAddBaseView, CommentEditBaseView, CommentDeleteBaseView
│   ├── common/                 # Shared code with no app dependency: helpers/storage.py (`catalog_logos` storage, `logo_upload_to`, `delete_stored`, `AppServedS3Storage`), views/LogoFileView.py (serves logos at `/logos/<name>`), urls.py
│   ├── config/                 # ConfigRecord model; TOML/JSON/YAML intake; state machine (DRAFT→VALIDATED→SUBMITTED)
│   │   ├── apis/               # REST: ConfigSubmitAPI, ConfigValidateAPI
│   │   ├── templatetags/       # config_tags.py — kind_label filter
│   │   ├── tests/              # APITestCase + fixture data (test-project.toml)
│   │   └── views/              # ConfigRecordCreateView, ConfigRecordUpdateView, ConfigRecordListView
│   ├── diagram/                # DiagramRecord model + ReactFlow editor view
│   │   ├── templates/          # diagram-create.html
│   │   └── views/              # DiagramRecordCreateView
│   ├── docs/                   # Wagtail CMS docs (served at /docs/); HomeDoc/FullDoc/SideDoc/SchemaDoc page types; registry.py auto-discovers Pydantic schemas; helpers/markdown_import.py parses the Markdown user docs; helpers/search.py (page text, ranking, `search_pages`) and views/search.py (`/docs/search/`, the search box in the sub navigation bar)
│   ├── domain/                 # Entity, EntityVersion, EntityRelationship models + domain DB layer
│   │   ├── apis/               # EntityFieldsAPI.py (GET /api/entity/<pk>/fields/, field descriptors for the pipeline panel)
│   │   ├── helpers/            # entity_update.py (shared validate/plan/apply, VALIDATOR_MAP, EXTRA_VALIDATORS, NORMALISERS, POST_APPLY_HOOKS, user_can_update, supports_update, strip_ui_keys, validate_new_metadata, form_fingerprint, `apply_update(complete=, confirm_warnings=)`), stage.py (entity stage: `entity_stage`, `stages_for`, `stage_context`, Complete mark; ADR 0037), entity_create.py (create_entity_from_metadata), entity_form.py (schema-driven update form builder/reader, widgets incl. `select` for enum fields, field_to_dict/fields_to_dicts, `LOCKED_FORM_FIELDS` read-only model run fields), team_rules.py (team name rule, name normaliser, team_has_members), model_rules.py (sync_model_team_link post-apply hook), entity_view.py (read-only display view model shared by the model, model run, dataset and task detail pages)
│   │   ├── views/              # EntityAccessGroupAddView, EntityAccessGroupRevokeView, EntityUpdateBaseView (edit → review → apply flow, `?embed=1` iframe mode; subclasses supply the templates, redirects and sidebar entity), EntityCreateBaseView (blank schema-driven form → validate → create entity + version + parent link; subclasses supply `kind`, `template_name`, `parent_label` and the parent, redirect and breadcrumb hooks)
│   │   ├── migrations/         # 0001_initial, 0002_updated_fields_catalog_authors, 0003_entity_stage_mark (Entity.completed_at / completed_by)
│   │   └── static/css/         # domain.css
│   ├── family/                 # Family + FamilyKind DB models; family contrib packages; SetFamilyView
│   │   ├── common/             # Shared base schemas and validators (schemas.py, validators.py, policies.py `BaseUpdatePolicy`, date_range.py `date_impacts` — the date rule of ADR 0038 §5)
│   │   ├── helpers/            # utils.py, metadata_display.py, metadata_form.py, schema_introspection.py, schema_collections.py, section_family.py — see §8
│   │   ├── contrib/
│   ├── registry.json       # single registry listing ALL families as a JSON array
│   │   │   ├── default/        # PIPES built-in family: schemas/, validators/, policies/ (per-kind update policies with the graph rules that need another entity, incl. TeamUpdatePolicy.py: warns about models naming a renamed team; field_rules/ — __init__.py the engine (`FieldType`, `Context`, `evaluate`, `complete_editable`), project.py, project_run.py, model.py, model_run.py, dataset.py, task.py with each kind's field types and named exceptions; ADR 0038)
│   │   │   └── gsc/           # GSC contrib family: schemas/, validators/, collection_views.py
│   │   ├── management/commands/  # sync_families
│   │   ├── templates/partials/ # partial templates
│   │   ├── tests/              # test_base_validator.py, test_context_processor.py, test_date_range.py, test_default_validator.py, test_field_rules_engine.py, test_field_rules_{project,project_run,model,model_run,dataset,task}.py, test_field_types.py, test_gsc_collection_views.py, test_gsc_example_dataset_schema.py, test_schema_collections.py, test_section_family.py, test_set_family_view.py, test_stage_policies.py, test_sync_families.py, test_update_policy_class.py
│   │   ├── views/              # SetFamilyView only
│   │   └── utils.py            # get_validator_class(family), get_kind_label(family, kind), get_collection_view_extractor(family, view_name)
│   ├── home/                   # Landing/home page; HomeView, PlatformTermsView (`/platform-terms/`), AssistantTermsView (`/assistant-terms/`), PublicationDisclaimerView (`/publication-disclaimers/`, name `publication_disclaimers`); the three legal pages are standalone templates (`platform-terms.html`, `assistant-terms.html`, `publication-disclaimers.html`) linked from the footer
│   ├── notification/           # Email notifications (ADR 0042), no models
│   │   ├── backends.py         # LocalFileEmailBackend: local-development email backend, one `.eml` file per message in `local-emails/` (ADR 0042)
│   │   ├── helpers/            # modules used by several emails sit directly in `helpers/` (plan.py `EmailPlan`/`RecipientGroup`/`send_plans`, the preview and recipient-selection core, ADR 0044; sender.py `fail_safe`, curators.py, addresses.py, item_contacts.py, items.py), and one package per event: intake/ (submitted.py, curation_requested.py, added_by_admin.py: emails on submission to a catalog and on an admin adding items, ADR 0043), approval/ (public_approval.py), curation/ (recipients.py who is notified, reminder.py), invitation/ (access_invitation.py)
│   │   ├── static/js/          # email-preview.js (two-step modal behaviour shared by every email-sending button, ADR 0044)
│   │   ├── templatetags/      # plan_tags.py (`is_ticked` for the preview), email_tags.py — `email_value` (email-safe nested metadata: inline styles, tables, one font size), `rows_dict`
│   │   ├── templates/notification/  # subject and body templates, one folder per event (intake/, approval/, curation/, invitation/) and preview/ (the step-2 preview partials and the shared #email-preview-modal)
│   │   └── tests/              # mirrors helpers/ (test_sender.py, test_backends.py, … and the intake/, approval/, curation/, invitation/ packages) plus test_email_tags.py
│   └── project/                # User personal dashboard (MyProject); all project views, APIs, and templates
│       ├── apis/               # PipelineLoadAPI, PipelineSaveAPI, ProjectRunLoadAPI, ProjectRunSaveAPI
│       ├── helpers/            # record_log.py (overview Record Log card data)
│       ├── static/css/         # myproject.css
│       ├── static/js/          # entity-update.js (add/remove rows on the update form), entity-update-embed.js (Cancel message to the pipeline drawer)
│       ├── templates/          # myproject.html + all project-*.html page templates; entity-update.html + partials/entity-update-body.html + partials/entity-form-field.html (update form); entity-create.html (create form, used by team create); embed-base.html + entity-update-embed.html + entity-update-done.html (update form inside the pipeline edit drawer); partials/project-record-log.html (overview Record Log card); partials/entity-view-sections.html (read-only metadata display shared by the detail pages, model first); partials/entity-stage-badge.html (stage badge, ADR 0037)
│       ├── templatetags/       # entity_view_tags.py — entity_text filter (http(s) link or escaped text in the entity display); impact_tags.py — impact_badge tag and SEVERITY_COLOURS (severity badges in the review table)
│       ├── tests/              # per-view test modules, see pipes/project/tests/
│       └── views/              # MyProjectView + all Project* views (list/overview/run/model/dataset/task/team CRUD); ProjectUpdateView, ProjectRunUpdateView, ProjectTeamUpdateView, ProjectModelUpdateView, ProjectModelRunUpdateView, ProjectDatasetUpdateView, ProjectTaskUpdateView (update forms; supply template, breadcrumbs, redirects and sidebar entity to the domain's EntityUpdateBaseView); ProjectTeamCreateView (domain's EntityCreateBaseView), ProjectTeamDeleteView (POST, Admin; blocked while the team has members)
│
├── reactflow/                  # React/Webpack frontend (diagram editor + pipeline viewers)
│   ├── src/
│   │   ├── editor.jsx                    # ReactFlow diagram editor entry point
│   │   ├── index.jsx                     # Secondary entry point
│   │   ├── common/                       # Shared components imported by both viewer bundles
│   │   │   ├── AttributePanel.jsx        # Handles node + edge selection; defaults to root entity metadata when nothing selected; read-only view, stage badge, Edit button that opens the update drawer
│   │   │   ├── FieldsView.jsx            # Structured read-only view of the field descriptors
│   │   │   ├── EditDrawer.jsx            # Right-hand drawer hosting the update page in an iframe (?embed=1)
│   │   │   ├── StageBadge.jsx            # Entity stage badge in the panel header (ADR 0037)
│   │   │   ├── panelLogic.js             # Pure panel logic (URLs, message acceptance, view model, root metadata update, stage badge)
│   │   │   ├── layout.js                 # ELK_OPTIONS, ARROW_MARKER, EDGE_DEFAULTS, applyElkLayout
│   │   │   └── nodes/                    # BaseNode.jsx + per-kind node components (all 8)
│   │   ├── project-pipeline/             # Project pipeline viewer bundle
│   │   │   ├── index.jsx                 # Exports window.initProjectPipelineViewer
│   │   │   └── ProjectPipelineViewer.jsx
│   │   └── project-run-pipeline/         # Project run pipeline viewer bundle
│   │       ├── index.jsx                 # Exports window.initProjectRunPipelineViewer
│   │       └── ProjectRunPipelineViewer.jsx
│   ├── tests/                  # node --test suites for panelLogic, FieldsView, EditDrawer, StageBadge (npm test)
│   ├── package.json            # @xyflow/react, React 19, Webpack 5, elkjs
│   └── webpack.config.js       # Entry: reactflow, projectPipeline, projectRunPipeline
│
├── example-data/               # Sample configs by entity kind (projects, runs, models, datasets, tasks, catalog items); catalog items have default-family and `_gsc`-suffixed variants
├── scripts/                    # Utility scripts (e.g. cleanup_migrations.py)
│
└── static/                     # Project-level static files
    ├── bundles/                # Prebuilt Webpack production bundles, committed (rebuild with `npm run build` after changing reactflow/src)
    ├── images/                 # Logos and branding
    └── vendor/                 # Vendored libraries (e.g. Font Awesome, Frappe Gantt)
```

For module details of the modules, please read @docs/claude/02-project-structures.md

---

## 3. Architecture

Django + PostgreSQL backend with three client interfaces: REST API (DRF + drf-spectacular), server-rendered web (Django templates + Alpine.js + HTMX), and a Click-based CLI. The diagram editor and pipeline viewers are React/ReactFlow islands bundled via Webpack.

- **Auth:** `pipes/accounts` — Django or AWS Cognito backend, selected via `PIPES_AUTH_BACKEND` env var.
- **AuthZ:** RBAC — four roles (Viewer/Contributor/Editor/Admin) assigned via `GroupMembership`; access scoped through `GroupResourceBinding`. Most deletes require Admin (level 5); task deletes require Editor (level 3).
- **Frontend:** Django templates extend `base.html` (three-column layout). Alpine.js for inline reactivity; HTMX for partial updates. Three Webpack bundles: diagram editor, project pipeline viewer, project-run pipeline viewer. Square corners site-wide (only badges, avatars, icon tiles and small indicators stay rounded) and every confirmation is a centered modal; see the style conventions in the architecture doc.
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

To run the React/JavaScript tests (`reactflow/tests/`, `node --test`), use `docker compose exec webpack npm test`. After changing `reactflow/src/`, rebuild the committed bundles with `docker compose exec webpack npm run build` and commit only the bundles whose source changed.

DO NOT use any other virtual environment like `.venv`, or ones created from `pyenv`.

---

## 8. Module Naming Convention

Non-model, non-view helper modules (utility functions, schema-driven form/display logic, email senders, notification resolvers, etc.) live in a `helpers/` subpackage within their app — e.g. `pipes/catalog/helpers/`, `pipes/family/helpers/` — never as loose, arbitrarily-named files directly under the app directory (`pipes/<app>/utils.py`, `pipes/<app>/notify.py`, etc.). `models.py`, `views/`, `apis/`, `urls.py`, `admin.py`, `signals.py`, `serializers.py`, `backends.py` (Django email backends), and `templatetags/` keep their conventional Django locations; everything else that doesn't fit one of those roles goes in `helpers/`.

Code used only by a one-time data migration lives in `pipes/<app>/migrations/helpers/` (e.g. `pipes/catalog/migrations/helpers/per_catalog_items.py`), never in the app's `helpers/`. Short `RunPython` functions stay in the migration file itself. Django's migration loader ignores sub-packages, so `migrations/helpers/` is never mistaken for a migration.

Code shared among apps goes in `pipes/common/` (`pipes/common/helpers/` for helper modules), never in one app that the others then import from (e.g. `domain` must not import from `catalog`).
