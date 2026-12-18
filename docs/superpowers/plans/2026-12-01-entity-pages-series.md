# Model, Model Run, Dataset and Task Pages — Series Design and Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax.

**Autonomy note:** the user asked for this series to run unattended (they are away and could not answer questions); every open decision below was made from the project's own conventions (ADR 0030/0031/0032, the team work, the existing detail pages). The brainstorming/approval gate is waived by the user's instruction; calls are recorded in "Decisions" and in each ADR.

**Goal:** For `model`, `model_run`, `dataset` and `task` (in that order, one kind at a time), do what was done for projects, runs and teams: a readable detail page, an update page linked from the page's Actions dropdown, and the structured view plus edit drawer for the node in the pipeline panel. Each kind gets its own ADR (0033 model, 0034 model run, 0035 dataset, 0036 task), its own commits and docs.

**Architecture:** reuse the shared machinery (`VALIDATOR_MAP`, `EntityUpdateBaseView`, embed mode, descriptor API, drawer). Add: (a) a server-rendered read-only display component built from the same field tree (so every detail page shows ALL attributes as readable sections), (b) short update routes keyed on the entity, (c) a post-apply hook mechanism (used by `model` to keep its team link in sync with `modeling_team`), (d) a `select` widget for enum fields (used by `task.status`).

**Tech Stack:** Django 5, Pydantic v2, Django templates + Bootstrap, React/Webpack (committed production bundles), `node --test`.

## Design decisions (made autonomously)

1. **Scope per kind:** detail page improvement, update page (edit → Review with the existing impact policy → Apply; embed mode for the drawer), Actions dropdown (Edit for Editors and above, Delete for Admins as today), pipeline node structured view + drawer edit. **No create forms** for these kinds: they come from config intake today ("From Config" menus) and their creation parents are multi-level; the ADRs state this. **Delete views are unchanged** (they exist, cascade via `downstream()` by design and already use a confirmation modal; verify each page's delete modal is a centered Bootstrap modal and fix if not).
2. **Validators:** `VALIDATOR_MAP` gains `model: ModelValidator`, `model_run: ModelRunValidator`, `dataset: DatasetValidator`, `task: TaskValidator` (one per kind phase). Access is already resolved through the owning project (`user_can_update`, `owning_projects` via `upstream`). Impact policies already exist for all four kinds (`ModelUpdatePolicy`, `ModelRunUpdatePolicy`, `DatasetUpdatePolicy`, `TaskUpdatePolicy`); no new name-uniqueness rules.
3. **Short update routes keyed on the entity** (needed because the pipeline node only knows its own pk): `project/<project_pk>/models/<model_pk>/update/` (`project_model_update`), `project/<project_pk>/model-runs/<model_run_pk>/update/` (`project_model_run_update`), `project/<project_pk>/datasets/<dataset_pk>/update/` (`project_dataset_update`), `project/<project_pk>/tasks/<task_pk>/update/` (`project_task_update`). The entity is `downstream(project).filter(kind=…)` (404 otherwise); success and cancel redirect to the kind's existing detail page, whose URL args (model/run/model-run ancestry) are computed from the entity's ancestors with a small helper (`ancestry` of the entity through `upstream`, picking the nearest `model`, `project_run`, `model_run` ancestors that are consistent with the existing detail views' lookups). The sidebar entity is the project; the Models/Datasets/Tasks sidebar item highlights for the update URL names.
4. **Shared display component** (built in the model phase, reused by the others): `pipes/domain/helpers/entity_view.py` — `build_view_sections(fields: list[dict]) -> {'overview': [{'label','text'}], 'sections': [{'key','label','kind','count','showCount','collapsed', …}]}` is a Python port of `reactflow/src/common/panelLogic.js:buildViewModel` (same output shape and rules: scalars into the Overview in schema order; `group` → pairs without a count badge; `rows` → table; `list` → list; `dict`/`json`/`readonly` → pairs/list/text; nothing truncated; sections with more than 5 items start collapsed), plus `entity_view_context(entity) -> dict | None` (schema class via `schema_class_for`, fields via `build_entity_form_fields` + `fields_to_dicts`, view model; `None` when the kind has no schema). A partial `pipes/project/templates/partials/entity-view-sections.html` renders it (overview table + collapsible `<details>` sections; table sections horizontally scrollable; text escaped). Each detail page includes it for the entity's metadata while keeping its existing relationship content (runs, datasets, tasks, team, etc.).
5. **Post-apply hooks:** `entity_update.POST_APPLY_HOOKS: dict[str, Callable[[Entity, dict, dict, user], None]]` run inside `apply_update`'s transaction after the version is saved with `(entity, old_metadata, new_metadata, user)`. `model` registers `sync_model_team_link` (new `pipes/domain/helpers/model_rules.py`): when the trimmed `modeling_team` changed, delete every `EntityRelationship(label='affiliated', target=model)`; if a team in `downstream(project).filter(kind='team')` for any owning project has exactly that trimmed name (intake matches by exact name), create `affiliated` team→model (`created_by=user`); a name with no team leaves the model unlinked.
6. **Enum widget:** `entity_form` classifies an `Enum` annotation (str-valued, optionally Optional) as widget `select` with `choices` (list of values) on `FormField` (serialised by `field_to_dict` as `choices`); the field partial renders a `<select>` (with an empty option when optional); the reader keeps the posted value as a string (the validator rejects values outside the enum); the React `buildViewModel` treats `select` as a scalar (overview). Used by `task.status`.
7. **Pipeline:** each kind is added to `FIELDS_KINDS` (`reactflow/src/common/AttributePanel.jsx`) and to `updateUrls` in EVERY page that mounts a pipeline viewer (`grep initProject…Viewer pipes/project/templates`): `project-pipeline.html` and `project-run-detail.html` (and any model/other page that mounts one), each URL built with `{% url … 987654321 as var %}` + `|escapejs` + `.replace("987654321", "__pk__")`. The production bundles (`static/bundles/projectPipeline.js`, `projectRunPipeline.js`) are rebuilt and committed at the end of each kind phase.
8. **Task example (user request):** the user has no task locally. In the task phase an implementer creates ONE example task in the local dev database (idempotent by name) under dataset 149 of project 133 if it exists, otherwise under any dataset in the dev DB (`Entity(kind='task')`, current `EntityVersion` with metadata valid for `TaskSchema` — name, label `QAQC`, description, assignee person, status `PENDING`, two steps, dates, source_code, input/output dataset names, parameters — and `EntityRelationship(dataset → task, label='used')`), and reports the resulting `/project/<pk>/tasks/<task_pk>/` URL. It follows `example-data/tasks/*` for realistic content. Tests never depend on this dev data.
9. **Docs:** each phase updates its ADR to Accepted, ADR 0030 (enabled kinds), ADR 0031 (served kinds), ADR 0003 (permission table rows), ADR 0007 (page descriptions), `docs/claude/02-project-structures.md`, `CLAUDE.md` tree, and commits.

## Global Constraints

- Permissions: edit = Editor (level 3) via `user_can_update(user, entity, 3)` (project-level roles resolve through `owning_projects`); Delete stays Admin (5) and unchanged; Viewers/Contributors see no Edit; every new URL for a pk of another project or another kind is 404.
- Update views subclass `EntityUpdateBaseView` (set `kind`, `template_name = 'entity-update.html'`, `embed_template_name = 'entity-update-embed.html'`, `get_entity`, `get_sidebar_entity` = the project, success/cancel = the kind's detail URL, breadcrumbs mirroring the detail page's trail + "Update"); mirror `ProjectTeamUpdateView.py` / `ProjectRunUpdateView.py` and their tests.
- Domain code must not import `pipes.project` or `pipes.catalog`; project code must not import `pipes.catalog`; helpers in `helpers/`; one view class per file; user text auto-escaped, no `|safe`; square corners; confirmations are centered Bootstrap modals; top-level `_` keys never persisted (`strip_ui_keys`).
- The detail pages keep ALL of their current content and links (runs lists, relationships, delete modals, breadcrumbs, sidebar); only the metadata display is replaced/extended and the Actions menu gains Edit.
- Bundles: `static/bundles/` are prebuilt and committed. Only the last task of each phase rebuilds them (`docker compose exec webpack npm run build`, commit ONLY `projectPipeline.js` and `projectRunPipeline.js`, `git checkout -- static/bundles/reactflow.js` and any other modified bundle). Every other task: NEVER `git add` anything under `static/bundles` (the watch container rewrites it).
- Backend tests: `docker compose exec app python manage.py test <paths> --settings pipes.settings.local --noinput` (retry on a test-DB collision; another agent may be running tests); JS tests: `docker compose exec webpack npm test`.
- Known pre-existing failures (unrelated): `test_overview_admin_gets_descendants_by_kind`; config tests `test_save_with_valid_content_sets_validated_status`, `test_submit_creates_project_entity_and_redirects`, `test_explicit_binding_surfaces_record`; Cognito tests in `pipes.accounts`; `pipes.assistant` consumer/tools tests.
- Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`; explicit `git add`; never amend.

## Review Focus (series)

1. A detail page never loses existing content; the display shows every schema field (nothing truncated, nested rows/lists/dicts visible) and escapes user text.
2. Update pages: access (project-level Editor passes via `owning_projects`; other-project entity 404; Viewer/Contributor 403), the redirect target computed correctly for deep ancestry (dataset, model run), embed mode, untouched submit = "No changes", impact warnings via the kind's policy.
3. Model: changing `modeling_team` relinks `affiliated` correctly (old edge removed, new edge to the named team, none when no such team) inside the apply transaction.
4. Pipeline: the kind's node shows the structured view, Edit opens the drawer at the right URL (`__pk__` filled), on every page that mounts a viewer.
5. Task: `status` select validates; the example task exists and its page renders.

---

## Phase 1 — Model (ADR 0033)

### Task M1: ADR 0033 (docs only, before code)
**Files:** Create `docs/ADRs/0033-model-pages.md`; modify `docs/claude/04-adrs-table.md`.
- [ ] Write ADR 0033 (Date 2026-12-01, Status `Proposed`; Context/Decision/Alternatives/Consequences/Related 0030, 0031, 0032, 0007) covering: the model pages (detail display, `project_model_update` route, Actions menu), the series-wide shared decisions in "Design decisions" 3-6 above (short routes, shared display component, post-apply hooks, enum select widget — stated as facts), the model team-link sync rule, no create form and unchanged delete, pipeline node. Add the table row. Commit `docs: ADR 0033 model pages`.

### Task M2: Model update page, validator and team-link hook
**Files:** Modify `pipes/domain/helpers/entity_update.py` (`VALIDATOR_MAP['model']`, `POST_APPLY_HOOKS`, run hooks inside `apply_update`'s transaction); Create `pipes/domain/helpers/model_rules.py` (`sync_model_team_link(entity, old_metadata, new_metadata, user) -> None`), `pipes/project/views/ProjectModelUpdateView.py`; Modify `pipes/project/views/__init__.py`, `pipes/project/urls.py`, `pipes/project/templates/project-left-sidebar.html`. Tests: `pipes/domain/tests/test_model_rules.py`, `pipes/domain/tests/test_entity_update.py`, `pipes/project/tests/test_project_model_update_view.py` (new).
- [ ] Tests first (see Review Focus 2, 3): hook behaviour (relink, remove, no team, unchanged name, whitespace-only change, hook not run on a refused apply, hook failure rolls back the whole apply); update view matrix, 404s (wrong project, non-model pk, model of another project), GET fields (all `ModelSchema` fields incl. `scenario_mappings` rows with nested `project_scenarios` list, `requirements` dict, `other` dict), untouched review no-change, edit+apply+redirect to `project_model_detail` + `updated_by`, invalid input re-render, date-window impact warnings via `ModelUpdatePolicy`, stale fingerprint, embed variant, GSC project model (kind label "Tool").
- [ ] Implement; verify `pipes.domain pipes.project pipes.family`; commit `feat(project): model update page and team-link sync`.

### Task M3: Shared display component and the model detail page
**Files:** Create `pipes/domain/helpers/entity_view.py`, `pipes/project/templates/partials/entity-view-sections.html`; modify `pipes/project/views/ProjectModelDetailView.py`, `pipes/project/templates/project-model-detail.html`. Tests: `pipes/domain/tests/test_entity_view.py` (new; shape parity with `reactflow/tests/panelLogic.test.js` cases: owner-like group without badge, rows table with nested cells, list items, dict pairs with nested lists, collapse at >5, empty values `—`, dates `YYYY-MM-DD`, no truncation, `_` keys absent), `pipes/project/tests/test_project_model_detail_view.py` (extend).
- [ ] Tests first; implement the Python view-model + partial; rework the model detail page: keep every existing block (affiliated team, runs/model runs table, delete modal, breadcrumbs, sidebar), show the metadata through the shared partial, and make the Actions dropdown visible to Editors with `Edit <model label>` → `project_model_update` (Delete stays Admin-only in a Danger Zone). Add `is_editor` to the view context. Tests assert: all `ModelSchema` fields visible for a rich model (assumptions list, requirements dict, scenario mappings table), escaping of `<script>`, Edit visible to Editor and hidden from Viewer/Contributor, Delete only for Admin, existing content still present. Commit `feat(project): readable model detail page with an Edit action`.

### Task M4: Model node in the pipeline, bundles, docs
**Files:** `reactflow/src/common/AttributePanel.jsx` (`FIELDS_KINDS` += `model`), every template that mounts a viewer (`updateUrls.model`), `reactflow/tests/panelLogic.test.js` (model case), `pipes/project/tests/test_pipeline_templates.py`, `pipes/domain/tests/test_entity_fields_api.py` (serves a model); docs: ADR 0033 → Accepted, ADR 0030/0031/0003/0007, `docs/claude/02-project-structures.md`, `CLAUDE.md`.
- [ ] Tests first; implement; run Django + `npm test` + webpack log; rebuild production bundles LAST (see Global Constraints) and commit them separately; update docs; run `pipes.domain pipes.project pipes.family`; commits `feat(reactflow): model node uses the structured view and edit drawer`, `build: rebuild pipeline viewer bundles`, `docs: ADR 0033 accepted; model pages documented`.

## Phase 2 — Model run (ADR 0034)

### Task R1: ADR 0034 (docs only) — `docs/ADRs/0034-model-run-pages.md` + table row; model run pages, route `project_model_run_update`, details specific to `ModelRunSchema` (name, description, version, assumptions list, notes, source_code group, config dict, env_deps dict, datasets), reuse of ADR 0033's shared decisions. Commit `docs: ADR 0034 model run pages`.

### Task R2: Model run update page
**Files:** `VALIDATOR_MAP['model_run'] = ModelRunValidator`; `pipes/project/views/ProjectModelRunUpdateView.py`; route `project/<project_pk>/model-runs/<model_run_pk>/update/` name `project_model_run_update`; sidebar highlight; tests `pipes/project/tests/test_project_model_run_update_view.py` (+ `test_entity_update.py` additions). The detail URL (`project_model_run_detail`: `project/<project_pk>/models/<model_pk>/runs/<run_pk>/`) args come from the model-run's ancestry (the model that `performs` it). Tests per Review Focus 2 incl. deep-ancestry redirect, config/env_deps dict editing, source_code group.
- [ ] Tests, implement, verify, commit `feat(project): model run update page`.

### Task R3: Model run detail page
**Files:** `ProjectModelRunDetailView.py`, `project-model-run-detail.html`, tests (extend). Same pattern as M3 using the shared component; Actions: Edit for Editors (`project_model_run_update`), Delete for Admin; keep datasets list and other blocks. Commit `feat(project): readable model run detail page with an Edit action`.

### Task R4: Model run node, bundles, docs — as M4 for `model_run` (ADR 0034 Accepted, docs, bundles). Commits as M4.

## Phase 3 — Dataset (ADR 0035)

### Task D1: ADR 0035 — `docs/ADRs/0035-dataset-pages.md` + row; dataset specifics (`DatasetSchema` has nested groups `registration_author`, `temporal_info`, `spatial_info`, `source_code`, lists, dicts); route `project_dataset_update`. Commit `docs: ADR 0035 dataset pages`.

### Task D2: Dataset update page — `VALIDATOR_MAP['dataset'] = DatasetValidator`; `ProjectDatasetUpdateView`; route `project/<project_pk>/datasets/<dataset_pk>/update/`; the detail redirect needs `run_pk`, `model_pk`, `model_run_pk` from ancestry (the existing detail view resolves project_run via `downstream(project)`, model via `downstream(project)`, model_run via `performs`, dataset via `produced`): compute from the dataset's ancestors (`produced` source = model_run; `performs` source = model; the project run that `requires` the model); if the ancestry is ambiguous (e.g. a model required by several runs) use the first run in `pk` order for which the lookup chain in the detail view succeeds. Tests incl. a dataset whose model is required by two runs.
- [ ] Tests, implement, verify, commit `feat(project): dataset update page`.

### Task D3: Dataset detail page — `ProjectDatasetDetailView.py`, `project-dataset-detail.html` (keep the tasks-that-used-this-dataset list, delete modal, etc.), shared component, Edit action. Commit `feat(project): readable dataset detail page with an Edit action`.

### Task D4: Dataset node, bundles, docs — as M4 for `dataset`.

## Phase 4 — Task (ADR 0036)

### Task T1: ADR 0036 — `docs/ADRs/0036-task-pages.md` + row; `TaskSchema` specifics (status enum, steps rows, optional dates and source_code), the `select` widget decision, the example task. Commit `docs: ADR 0036 task pages`.

### Task T2: Enum `select` widget and the task update page
**Files:** `pipes/domain/helpers/entity_form.py` (`FormField.choices`, classification of `Enum`, reader), `field_to_dict`, `pipes/project/templates/partials/entity-form-field.html` (`<select>`), `reactflow/src/common/panelLogic.js` (`select` in `SCALAR_WIDGETS`) + node tests, `VALIDATOR_MAP['task'] = TaskValidator`, `ProjectTaskUpdateView`, route `project/<project_pk>/tasks/<task_pk>/update/` name `project_task_update`, sidebar highlight, tests (`pipes/domain/tests/test_entity_form.py`, `pipes/project/tests/test_entity_form_template.py`, `pipes/project/tests/test_project_task_update_view.py`). Details: `Optional` enum shows an empty option; an untouched submit is identity; a value outside the enum is a validation error with the attempted value re-rendered; the select has an accessible label; non-embed output of other widgets is unchanged.
- [ ] Tests, implement, verify (`docker compose exec webpack npm test`, webpack log), commit `feat(project): task update page and a select widget for enum fields`.

### Task T3: Task detail page and the example task
**Files:** `ProjectTaskDetailView.py`, `project-task-detail.html`, tests (extend); the local example (no committed script required; record the exact commands in the report).
- [ ] Create the example task in the local dev DB as in Design decision 8 (verify it renders: `docker compose exec app python manage.py shell …` then GET the page with the test client as a superuser and report the URL); same detail-page pattern as M3 with Edit action; keep the dataset links and delete modal. Commit `feat(project): readable task detail page with an Edit action`.

### Task T4: Task node, bundles, docs, final series verification — as M4 for `task` (ADR 0036 Accepted); final: `docs/claude/02-project-structures.md` and CLAUDE.md fully list the four kinds' views/routes/templates; full verification `pipes.domain pipes.project pipes.family`, `manage.py check`, `npm test`; commits as M4.

---

## Self-review notes
- The four phases are the same template; the model phase carries the new shared pieces (display component, hook mechanism); the task phase adds the select widget. Later phases only add the kind's validator, view, route, page and node wiring.
- Calls to flag in the morning report: no create forms; model team-link sync on `modeling_team` change; short update routes; enum select widget; example task created in the local dev DB.
