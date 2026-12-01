# Architecture Decision Records (ADRs)

This table is an index, not a summary — read the linked ADR for details before relying on anything beyond the one-line gist below.

| ADR | File | Topic |
|-----|------|-------------|
| 0001 | `docs/ADRs/0001-domain-models.md` | Core entity vocabulary, relationships, domain layers |
| 0002 | `docs/ADRs/0002-user-authentication.md` | Auth backends: Django (`InternalAuthBackend`) vs. AWS Cognito (`CognitoAuthBackend`), selected via `PIPES_AUTH_BACKEND`; registration/password-reset flows per backend |
| 0003 | `docs/ADRs/0003-user-authorization.md` | RBAC design — `AccessGroup`/`GroupMembership`/`GroupResourceBinding`; `UserResourceBinding` is creator-auto-bind only |
| 0004 | `docs/ADRs/0004-domain-entity.md` | Domain entity graph — `Entity`/`EntityVersion`/`EntityRelationship`; family+kind drive schema/validator lookup; DAG traversal via CTEs |
| 0005 | `docs/ADRs/0005-config-intake.md` | Config/diagram intake — `ConfigRecord` state machine (`DRAFT→VALIDATED→SUBMITTED`), `context_kind`, validator dispatch by context |
| 0006 | `docs/ADRs/0006-family-contrib.md` | Validator registry — `Family`/`FamilyKind` models, `registry.json`, `sync_families` |
| 0007 | `docs/ADRs/0007-default-family.md` | Default family's 7 kinds and entity hierarchy (`runs`/`requires`/`performs`/`produced`) |
| 0008 | `docs/ADRs/0008-validator-design.md` | Validator design — `DefaultValidator` orchestrator + per-kind sub-validators, two-layer (Pydantic + domain rule) validation |
| 0009 | `docs/ADRs/0009-pipeline-viewer.md` | Pipeline viewer — canonical `DiagramRecord` per project/project_run, elkjs layout, per-kind ReactFlow nodes |
| 0010 | `docs/ADRs/0010-project-run-viewer.md` | Project run viewer — `ModelHandoff`/`ModelTopology` schemas, handoff edges, shared `src/common/` viewer components |
| 0011 | `docs/ADRs/0011-family-context.md` | Session-backed active family + `active_family_context` processor driving family-aware UI labels app-wide; My Catalog opens on IFAC, My Project on Default |
| 0012 | `docs/ADRs/0012-catalog-design.md` | Catalog design — `Catalog`/`CatalogGroup`/`CatalogItem`, visibility (public/private), RBAC targets |
| 0013 | `docs/ADRs/0013-docs-design.md` | Docs system — Wagtail page types, schema auto-discovery, `ViewSideDocBinding` |
| 0014 | `docs/ADRs/0014-s3-media-storage.md` | S3 media storage in production; local dev keeps `FileSystemStorage` |
| 0015 | `docs/ADRs/0015-update-impact-plan.md` | Entity attribute update with impact analysis — `ImpactAnalyzer` walks the DAG via per-kind `FieldUpdatePolicy` classes |
| 0016 | `docs/ADRs/0016-catalog-curation.md` | Catalog curation — schema-driven metadata form (status and visibility: see ADR 0029) |
| 0017 | `docs/ADRs/0017-ai-assistant.md` | AI assistant — WebSocket-streamed LangChain agent, pluggable LLM backend, RBAC-scoped read-only tools |
| 0018 | `docs/ADRs/0018-api-key-design.md` | API key design — `APIKeyModel` (SHA-256 hashed), `APIKeyAuthentication`, self-service key management |
| 0019 | `docs/ADRs/0019-catalog-api.md` | Catalog REST API — read-only endpoints under `/api/catalog*`, mirrors web RBAC, Swagger via drf-spectacular |
| 0020 | `docs/ADRs/0020-catalog-curator.md` | Catalog Curator role (level 4, Admin at 5), exact-match curation permission at catalog/group/ungrouped scope; per-catalog status lives on `CatalogItem` (ADR 0029) |
| 0021 | `docs/ADRs/0021-unified-collaborator-management.md` | Curator becomes a plain role+binding check (no dedicated groups); unified Collaborators panel for Catalog/CatalogGroup |
| 0022 | `docs/ADRs/0022-catalog-curation-page-inline-access.md` | Catalog Manage page's per-section curation roster moves inline; reinstates an "ungrouped items" curator scope as `CatalogUngroupedScope` |
| 0023 | `docs/ADRs/0023-public-approval-status.md` | `CatalogItem.approved_public` (per catalog item, applies to the live copy) — requires Version Curated + Publication Disclaimers agreement; confirmation email on approval |
| 0024 | `docs/ADRs/0024-catalog-curator-email-notification.md` | Per-section "Send curation reminder email" action (one per CatalogGroup/Ungrouped), never catalog-wide |
| 0025 | `docs/ADRs/0025-anonymous-public-catalog-access.md` | Anonymous visitors can browse public catalogs and view live, approved-for-public items |
| 0026 | `docs/ADRs/0026-catalog-config-inventory-merge.md` | Catalog model/dataset list pages combine Configs-in-Flight + Inventory sections; `catalog_config_record_*` list route replaced by per-kind config create/update/delete routes; idempotent resubmit |
| 0027 | `docs/ADRs/0027-access-invitation.md` | `AccessInvitation` model — invite a user by email to an `AccessGroup` (or, superuser-only, with no group) before they have a PIPES account; resolves into `GroupMembership`(s) on registration across both auth backends |
| 0028 | `docs/ADRs/0028-catalog-examples-browser.md` | Catalog Examples Browser — schema-marker-driven generic collection views, starting with IFAC example datasets |
| 0029 | `docs/ADRs/0029-catalog-item-versioning-and-curation-workflow.md` | Per-catalog `CatalogItem` with live/pending metadata copies of an in-place-edited master; status stored on the item; lifecycle Version Initialized → Curation Required → In Curation → Version Curated (+ Approved Public); one edit page per object; visible stepper/overview; data-preserving migration |
| 0030 | `docs/ADRs/0030-project-update-all.md` | Entity update for project, project run, model, model run, dataset, task — shared `entity_update` module (validate/impact-plan/apply) behind both the pipeline panel APIs and per-kind schema-driven update forms; rolled out one kind at a time starting with project; Editor level 3; project code independent of catalog |
| 0031 | `docs/ADRs/0031-pipeline-panel-embedded-update.md` | Pipeline node panel — structured view from the update form's field tree (`GET /api/entity/<pk>/fields/`) and an embedded update drawer (iframe `?embed=1`, same-origin framing and postMessage contract); `_`-prefixed metadata keys never persisted |
| 0032 | `docs/ADRs/0032-project-team-management.md` | Project team management — create (generic `EntityCreateBaseView`), update through the shared flow, delete blocked while the team has members and removing only the team and its relationships, team name rule (unique per project, trimmed), `TeamUpdatePolicy` rename warning, pipeline team node |
| 0033 | `docs/ADRs/0033-model-pages.md` | Model pages — readable detail via the shared display component (`entity_view.py` + `entity-view-sections.html`), `project_model_update` (short entity-keyed route), `POST_APPLY_HOOKS` and the `modeling_team` → `affiliated` link sync, pipeline model node with drawer edit; no create form, delete unchanged |
| 0034 | `docs/ADRs/0034-model-run-pages.md` | Model run pages — readable detail via the shared display component, `project_model_run_update` (short entity-keyed route; redirect target from the `performs` edge), `VALIDATOR_MAP['model_run']`, pipeline model run node with drawer edit; no create form, delete unchanged |
| 0035 | `docs/ADRs/0035-dataset-pages.md` | Dataset pages — readable detail via the shared display component, `project_dataset_update` (short entity-keyed route; redirect args from the `produced`, `performs` and `requires` edges, lowest pk), `VALIDATOR_MAP['dataset']`, pipeline dataset node with drawer edit; no create form, delete unchanged |
| 0036 | `docs/ADRs/0036-task-pages.md` | Task pages — readable detail via the shared display component, `project_task_update` (short entity-keyed route), `VALIDATOR_MAP['task']`, the enum `select` widget (`FormField.choices`, `task.status`), pipeline task node (project pipeline) with drawer edit; Editor edits and deletes; no create form; example task in the local dev database only |
| 0037 | `docs/ADRs/0037-entity-stage.md` | Entity stage — Planning / In Progress derived from the graph (`pipes/domain/helpers/stage.py`), Complete stored on `Entity` (`completed_at`/`completed_by`, Mark as Complete checkbox on the update form; a task's stage follows `status`); the update rules read the stage (what may change at each stage: ADR 0038); stage badge on detail pages, lists and the pipeline panel |
| 0038 | `docs/ADRs/0038-update-policies.md` | Update policies — every schema field is Structural, Key Non-structural or Non-structural (`field_rules/` package per kind, checked against the team's `UpdateFields.json`); the `evaluate` engine turns field type + stage + named exceptions into `info`/`warning`/`conflict` rows; one date rule (`date_range.py`); `warning` needs the confirm tick (`confirm_warnings`), `conflict` blocks Apply; supersedes ADR 0037's Complete allowlist; clone, archive and dataset versioning are named outcomes, not built |
