# Pipeline Node Panel: Structured View and Embedded Update Drawer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** In the project and project run pipeline viewers, make the right-hand node panel show every attribute readably, and make "Edit" open the real update page (ADR 0030) in a wide drawer.

**Architecture:** A new descriptor API (`GET /api/entity/<pk>/fields/`) returns the update form's field tree; React renders it read-only in the panel. The existing update pages gain an `?embed=1` mode (no site chrome, same-origin framing, postMessage result) that a React drawer hosts in an iframe. UI-only `_` keys are dropped on every save.

**Tech Stack:** Django 5 / DRF, Django templates + Bootstrap, React 19 + Webpack 5 (container `webpack` watches and rebuilds), `node --test` for pure-JS logic.

**Spec:** `docs/superpowers/specs/2026-11-30-entity-panel-design.md` (read it first). Related: ADR 0030 (`docs/ADRs/0030-project-update-all.md`).

## Global Constraints

- Only `project` and `project_run` have update pages (`VALIDATOR_MAP` in `pipes/domain/helpers/entity_update.py`); the descriptor API and the drawer serve exactly those kinds. Other node kinds keep the legacy panel editor.
- Domain code must not import `pipes.project` or `pipes.catalog`; project code must not import `pipes.catalog`.
- Embedded update pages (and only they) may be framed, same-origin only: `xframe_options_sameorigin` on `?embed=1` responses; every other response keeps `X-Frame-Options: DENY`.
- postMessage contract (both directions of trust): sender posts `{source: 'pipes-entity-update', type: 'applied' | 'cancel', ...}` with `targetOrigin = window.location.origin`; receiver accepts only `event.origin === window.location.origin`, `event.source === iframe.contentWindow`, `data.source === 'pipes-entity-update'`.
- A top-level metadata key starting with `_` is reserved for UI state: never persisted, never shown, never counted as a change. Nested keys are untouched.
- Square corners (no new rounded styles), centered Bootstrap modal for confirmations (the drawer is not a confirmation), all user text auto-escaped / rendered as React text (no `dangerouslySetInnerHTML`, no `|safe`).
- Helper modules live in `helpers/`; views one class per file; new API modules in `pipes/domain/apis/`.
- Backend tests: `docker compose exec app python manage.py test <dotted.paths> --settings pipes.settings.local` (no other venv). JS tests: `docker compose exec webpack npm test` (`node --test tests/` in `/app/reactflow`). The bundle builds in the running `webpack` container; confirm with `docker compose logs webpack --tail 30` showing `compiled successfully` after JS changes.
- Known pre-existing failures (identical on baseline commit, unrelated): `pipes.project.tests.test_project_overview_view...test_overview_admin_gets_descendants_by_kind`; `pipes.config` tests `test_save_with_valid_content_sets_validated_status`, `test_submit_creates_project_entity_and_redirects`, `test_explicit_binding_surfaces_record`; the Cognito tests in `pipes.accounts.tests.test_accounts`; `pipes.assistant.tests.test_consumer` / `test_tools.test_returns_accessible_config`.
- Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`; commit only the task's files with explicit `git add`.

## Review Focus

1. **Embed flow never loses embed mode or shows site chrome**: validation-error re-render, Back to edit, review, stale-form refusal (redirect), conflict refusal, apply success — Task 3.
2. **Message trust**: a `message` event from another origin, from another window, or without `source: 'pipes-entity-update'` must not close the drawer or touch node data — Task 4 (logic) and Task 6.
3. **Descriptor API access and content**: a project-level Viewer can read; a non-collaborator gets 403; unsupported kinds get 404; no `_` keys; hostile strings (`<script>`) appear only as JSON data — Task 2.
4. **`_`-key rule precision**: stripping only top-level `_` keys; an existing stored `_entity_pk` is removed on the next apply without appearing in the change summary; the panel's legacy apply body and both APIs go through it — Task 2, Task 5.
5. **Stale UI after the drawer**: root default node/header, canvas node and selected node all show the new metadata; a descriptor response for node A arriving after node B was selected must be ignored; Edit is hidden when `can_edit` is false — Task 5, Task 6.

---

### Task 1: ADR 0031 (before any code)

**Files:**
- Create: `docs/ADRs/0031-pipeline-panel-embedded-update.md`
- Modify: `docs/claude/04-adrs-table.md` (add the row)

**Interfaces:** none (docs).

- [ ] **Step 1: Write ADR 0031** in the format of ADR 0030 (Date 2026-11-30, Updated same, Status `Proposed`, sections Context / Decision / Alternatives Considered / Consequences / Related). Content comes from the spec: descriptor API (§1), panel view (§2), drawer and message contract (§3), embed mode of the update pages (§4), viewer wiring (§5), `_` key rule (§6), alternatives (React editor rebuild, widen only). Present-tense current-system wording, no change-history words. Related: ADR 0009, 0010, 0015, 0030.
- [ ] **Step 2: Add the table row** `| 0031 | docs/ADRs/0031-pipeline-panel-embedded-update.md | Pipeline node panel: structured view from the update form's field tree and an embedded update drawer |` to `docs/claude/04-adrs-table.md`.
- [ ] **Step 3: Commit** (`docs: ADR 0031 pipeline panel structured view and embedded update`).

---

### Task 2: Backend foundations — `_` keys, field serialiser, descriptor API

**Files:**
- Modify: `pipes/domain/helpers/entity_update.py`, `pipes/domain/helpers/entity_form.py`, `pipes/domain/urls.py`
- Create: `pipes/domain/apis/__init__.py`, `pipes/domain/apis/EntityFieldsAPI.py`
- Test: `pipes/domain/tests/test_entity_update.py`, `pipes/domain/tests/test_entity_form.py`, `pipes/domain/tests/test_entity_fields_api.py` (new), `pipes/project/tests/test_impact_apis.py`

**Interfaces:**
- Produces in `entity_update.py`: `strip_ui_keys(metadata: dict) -> dict` (a copy without top-level keys that start with `'_'`; non-dict input returns `{}`), and `supports_update(entity) -> bool` (`resolve_validator(entity) is not None`). `apply_update`, `plan_update` and `plan_changes` call `strip_ui_keys` on their proposed/changes argument first, so `_` keys are never validated, compared, planned or saved.
- Produces in `entity_form.py`: `field_to_dict(f: FormField) -> dict` with exactly the keys `name, label, widget, value, display, required, help, children, rows` (`children`: list of dicts; `rows`: list of lists of dicts; `value`: the stored value, with the missing-value sentinel replaced by `None`), and `fields_to_dicts(fields: list[FormField]) -> list[dict]`.
- Produces `EntityFieldsAPI` (`rest_framework.views.APIView`; `authentication_classes = [APIKeyAuthentication, SessionAuthentication]`, `IsAuthenticated`), route `api/entity/<int:pk>/fields/`, name `api_entity_fields`. `get` returns JSON `{entity_id, kind, kind_label, name, can_edit, fields}`; order of checks: entity 404, unsupported kind 404 (`not supports_update`), no current version 404, access 403 (`user_can_update(user, entity, min_level=1)`; superuser passes). `kind_label` = `get_kind_label(entity.family, entity.kind)`; `name` = `metadata.get('name') or entity.name`; `can_edit` = `user_can_update(user, entity, min_level=3)`; `fields` = `fields_to_dicts(build_entity_form_fields(metadata, schema_class_for(entity)))`.

- [ ] **Step 1: Write failing tests**
  - `test_entity_update.py`: `strip_ui_keys({'a': 1, '_x': 2, 'n': {'_y': 3}}) == {'a': 1, 'n': {'_y': 3}}`; `apply_update` with proposed containing `_entity_pk` and `_kind_label` stores metadata without them; a stored `_entity_pk` is removed on the next apply and `plan.change_summary` does not list it; `plan_update`/`plan_changes` ignore a `_`-only difference (empty `change_summary`); `supports_update` true for `project`/`project_run`, false for a `model` entity.
  - `test_entity_form.py`: `field_to_dict` round trip on `ProjectRunSchema` metadata (topology rows with nested handoffs, requirements dict, assumptions list): keys exactly as above, JSON-serialisable (`json.dumps` works), missing optional fields have `value` `None`, rows nesting preserved, no `_` entries.
  - `test_entity_fields_api.py`: project-level Viewer reads a project and a run (200, shape and `can_edit` false); project-level Editor `can_edit` true; non-collaborator 403; anonymous 403/401 (DRF default for session auth — assert not 200); `model` entity 404; entity without current version 404; unknown pk 404; metadata with `_entity_pk` and `<script>alert(1)</script>` in a description: response has no `_` field and the script text appears only inside a JSON string value (assert `response.json()` value equality and that the raw body, when decoded as JSON, round-trips).
  - `test_impact_apis.py`: posting `{'metadata': {..., '_entity_pk': 5, '_kind_label': 'x'}}` to `api_pipeline_apply` stores neither key; a `proposed_changes` with only `_` keys to `api_pipeline_impact` yields an empty `change_summary`.
- [ ] **Step 2: Run to verify failure** — `docker compose exec app python manage.py test pipes.domain.tests.test_entity_update pipes.domain.tests.test_entity_form pipes.domain.tests.test_entity_fields_api pipes.project.tests.test_impact_apis --settings pipes.settings.local`. Expected: failures/errors for the new tests.
- [ ] **Step 3: Implement** the interfaces above; register the route in `pipes/domain/urls.py`.
- [ ] **Step 4: Run to verify pass** (same command) plus `pipes.project pipes.family`. Expected: green except the known pre-existing failures.
- [ ] **Step 5: Commit** (`feat(domain): descriptor API for entity fields; drop UI-only keys on save`).

---

### Task 3: Embedded update pages

**Files:**
- Modify: `pipes/domain/views/EntityUpdateBaseView.py`, `pipes/project/views/ProjectUpdateView.py`, `pipes/project/views/ProjectRunUpdateView.py`, `pipes/project/templates/entity-update.html`
- Create: `pipes/project/templates/embed-base.html`, `pipes/project/templates/partials/entity-update-body.html`, `pipes/project/templates/entity-update-embed.html`, `pipes/project/templates/entity-update-done.html`, `pipes/project/static/js/entity-update-embed.js`
- Test: `pipes/project/tests/test_entity_update_embed.py` (new); existing `test_project_update_view.py`, `test_project_run_update_view.py` must keep passing unchanged.

**Interfaces:**
- `EntityUpdateBaseView` gains class attributes `embed_template_name: str | None = None` and `done_template_name = 'entity-update-done.html'`, a method `get_template_name(self) -> str` (the embed template when `self.embed`, else `template_name`; `Http404` when embed is requested but `embed_template_name` is unset), and `self.embed: bool` set in `dispatch` (`request.GET.get('embed') == '1' or request.POST.get('embed') == '1'`). `base_context` adds `embed`. All `render_*` use `get_template_name()`. Every response of an embed request (including redirects and the done page) is wrapped with `django.views.decorators.clickjacking.xframe_options_sameorigin` semantics (header `X-Frame-Options: SAMEORIGIN`); non-embed responses keep the middleware default `DENY`.
- Embed apply success: no redirect, no flash message; render `done_template_name` with context `entity_pk` and `metadata` (the stored current metadata, JSON-safe, passed through `json_script`). Stale-fingerprint refusal in embed mode redirects to `request.path + '?embed=1'` (message shown in the embedded page).
- `ProjectUpdateView` and `ProjectRunUpdateView` set `embed_template_name = 'entity-update-embed.html'`.
- Templates: `embed-base.html` is a standalone HTML document (viewport meta, Bootstrap CSS and bundle JS from `static/vendor/bootstrap`, Font Awesome from `static/vendor/fontawesome`, `css/myproject.css`, blocks `extra_styles`, `content`, `extra_scripts`; no navbar, sidebar, breadcrumbs, assistant, htmx). `partials/entity-update-body.html` holds everything that is now inside `{% block content %}` of `entity-update.html` (heading, errors, review tables, apply modal, edit form), parameterised by `embed`: when true, every `<form>` carries `<input type="hidden" name="embed" value="1">`, the Cancel link becomes `<button type="button" class="btn btn-outline-secondary btn-sm" data-embed-cancel>Cancel</button>`, the action buttons sit in a sticky bottom bar (`position: sticky; bottom: 0; background: #fff;`), and each top-level field whose widget is `group`, `rows`, `list`, `dict` or `json` is wrapped in `<details class="mb-3" open><summary class="fw-semibold">{{ f.label }}</summary>…</details>` (avoid printing the label twice). `entity-update.html` and `entity-update-embed.html` are thin shells that include the body. `entity-update-done.html` is a standalone page whose inline script posts `{source: 'pipes-entity-update', type: 'applied', entityPk, metadata}` to `window.parent` with `targetOrigin = window.location.origin` and shows "Saved." as text for the no-parent case. `entity-update-embed.js` handles clicks on `[data-embed-cancel]` by posting `{source: 'pipes-entity-update', type: 'cancel'}` the same way; loaded by the embed shell together with `js/entity-update.js` (rows Add/Remove).

- [ ] **Step 1: Write failing tests** in `test_entity_update_embed.py` for BOTH the project update URL and the run update URL (small helper that returns `(url, entity, editor_client)` per kind):
  - non-embed GET: `X-Frame-Options` is `DENY`, response contains the site chrome marker `assistant-fab`; embed GET (`?embed=1`): 200, header `SAMEORIGIN`, no `assistant-fab`, no `breadcrumb`, no `left-sidebar`/`project-left-sidebar` marker (choose markers present in the full page), contains `data-embed-cancel`, `entity-update-embed.js`, `entity-update.js`, `<details`, and `name="embed" value="1"` in the form.
  - review POST with `embed=1` keeps embed (no `assistant-fab`; Back-to-edit form and Apply form both carry `name="embed" value="1"`); validation-error re-render (blank name) stays embed; Back to edit (`action=edit`) stays embed; conflict refusal (patch `pipes.domain.helpers.entity_update.ImpactAnalyzer` to `can_apply=False`) stays embed; stale fingerprint: 302 to a URL ending `?embed=1`, and following it shows the stale message inside the embed page.
  - apply POST with `embed=1`: status 200 (not 302), template `entity-update-done.html`, body contains `pipes-entity-update` and `applied`, the stored metadata appears JSON-escaped (a description containing `</script><b>` must not break out: assert the raw `</script><b>` string is absent from the body), header `SAMEORIGIN`; DB updated, `updated_by` set; no flash message queued.
  - apply POST without `embed` still redirects (302) exactly as before; permission matrix unchanged for embed (Viewer 403, anonymous login redirect).
  - `?embed=1` on a kind with `embed_template_name` unset gives 404 (use a tiny `EntityUpdateBaseView` subclass defined in the test with only `template_name`).
- [ ] **Step 2: Run to verify failure** — `docker compose exec app python manage.py test pipes.project.tests.test_entity_update_embed --settings pipes.settings.local`. Expected: failures.
- [ ] **Step 3: Implement** the base-view changes, the templates and the JS per the interfaces; move the body into the partial with no visual change for the non-embed page.
- [ ] **Step 4: Run to verify pass** — the new module plus `pipes.project.tests.test_project_update_view pipes.project.tests.test_project_run_update_view pipes.project.tests.test_entity_form_template pipes.domain`. Expected: green.
- [ ] **Step 5: Commit** (`feat(domain): embeddable update pages with same-origin framing and a done message`).

---

### Task 4: Pure panel logic (JavaScript) and a test runner

**Files:**
- Create: `reactflow/src/common/panelLogic.js`, `reactflow/tests/panelLogic.test.js`
- Modify: `reactflow/package.json` (add script `"test": "node --test tests/"`)

**Interfaces** (ES module exports of `panelLogic.js`, no JSX, no DOM access):
- `UPDATE_MESSAGE_SOURCE = 'pipes-entity-update'`.
- `fillUpdateUrl(template: string, pk: string|number) -> string` (replaces every `__pk__`).
- `embedUrl(url: string) -> string` (appends `embed=1` with `?` or `&`).
- `isUpdateMessage(event, {origin, source}) -> boolean` (true only when `event.origin === origin`, `event.source === source` and `event.data?.source === UPDATE_MESSAGE_SOURCE`).
- `entityPkForNode(node) -> string|null` (`node.data._entity_pk` when set, else `node.id` when it is all digits, else `null` — so `__project__` without a pk gives `null`).
- `updateUrlForNode(node, updateUrls) -> string|null` (`updateUrls[node.type]` filled with the node's pk; `null` when the kind has no URL or the pk is unknown).
- `stripUiKeys(obj) -> object` (copy without top-level keys starting with `_`).
- `formatScalar(field) -> string` (`'—'` for empty/null/missing; dates as the first 10 characters; checkbox `Yes`/`No`; otherwise `display` or `String(value)`).
- `buildViewModel(fields) -> {overview: [{label, text}], sections: [{key, label, kind, count, collapsed, ...}]}`: scalar widgets (`text, textarea, number, date, checkbox`) go to `overview` in schema order; every other field becomes a section: `group` -> `{kind:'pairs', pairs:[{label,text}]}` (nested groups flattened as `Parent: Child`), `rows` -> `{kind:'table', columns:[label], rows:[[text]]}` (a nested `rows`/`group` cell is a multi-line `label: value` text), `list` -> `{kind:'list', items:[string]}`, `dict`/`json`/`readonly` -> `{kind:'pairs', pairs}` for objects, `{kind:'list'}` for arrays, `{kind:'text', text}` otherwise (values formatted recursively, nothing truncated). `count` is the number of items/rows/pairs; `collapsed` is true when `count > 5`.

- [ ] **Step 1: Write failing tests** (`node:test` + `node:assert/strict`) with fixtures that mirror `field_to_dict` output for a realistic project (owner group; scenarios/milestones/requirements rows; assumptions list) and run (assumptions/scenarios lists, requirements dict `{load_growth: 0.02, years: [2025, 2030]}`, topology rows with nested handoffs rows): `fillUpdateUrl` both placeholder and no-placeholder URLs; `embedUrl` with and without an existing query; `isUpdateMessage` accepts the exact trio and rejects: other origin, other source window, missing/different `data.source`, non-object data, `null` event data; `entityPkForNode` (`_entity_pk`, numeric id, `__run__` without pk -> null); `updateUrlForNode` for `project` (no placeholder), `project_run` (placeholder), unknown kind; `stripUiKeys` only top level; `formatScalar` cases; `buildViewModel`: owner appears as a `pairs` section with email/first/last (complete, not truncated), scenarios `table` with name and description columns and the full text of each description, milestones table with 4 rows and `collapsed` false/true by the >5 rule (add a fixture with 6), requirements dict pairs including the nested list value as `2025, 2030`, topology table cell containing the nested handoff text, `_`-free output.
- [ ] **Step 2: Run to verify failure** — `docker compose exec webpack npm test`. Expected: import/assert failures.
- [ ] **Step 3: Implement** `panelLogic.js` and the `npm test` script. (Node 25 detects ES module syntax in `.js`; if it prints a module-type warning, pass `--no-warnings` in the script; do NOT set `"type": "module"` in `package.json`, `webpack.config.js` is CommonJS.)
- [ ] **Step 4: Run to verify pass** — `docker compose exec webpack npm test`. Expected: all tests pass.
- [ ] **Step 5: Commit** (`feat(reactflow): panel logic helpers and node test runner`).

---

### Task 5: Panel view mode (React)

**Files:**
- Create: `reactflow/src/common/FieldsView.jsx`
- Modify: `reactflow/src/common/AttributePanel.jsx`

**Interfaces:**
- Consumes: `buildViewModel`, `entityPkForNode`, `stripUiKeys` from `panelLogic.js`; the API from Task 2 (`/api/entity/<pk>/fields/`).
- Produces: `FieldsView({fields})` (renders `buildViewModel(fields)`: an "Overview" label/value table, then one collapsible `<details>` section per section with a header showing the label and count; `pairs` as two-column rows, `table` as a small bordered table with a header row and horizontal scroll, `list` as `<ul>`, `text` as a paragraph; every value is rendered as React text, long text wraps).
- `AttributePanel` gains state `fieldsState: {pk, status: 'idle'|'loading'|'ready'|'error', data}` and prop `refreshKey` (number, default 0). When the selected node's `entityPkForNode(node)` is non-null and the node `type` is `project` or `project_run`, the panel fetches `/api/entity/<pk>/fields/` (same-origin credentials) in an effect keyed on `[pk, refreshKey]`, ignoring a response whose pk no longer matches the current selection. View mode: `ready` -> header (kind label + name from the response) + `FieldsView` + the existing Edit button (unchanged behaviour in this task); `loading`/`error`/unsupported -> the legacy `ReadOnlyFields`.
- Legacy improvements (all kinds): `renderValue` expands nested objects (indented key/value mini table), arrays of objects (one compact block per item with `label: value` lines) and long strings (no truncation); `RecursiveFieldEditor` and `ReadOnlyFields` hide keys starting with `_`; `handleApply` sends `metadata: stripUiKeys(draft)`; `handleSubmit` already skips `_` keys.

- [ ] **Step 1: Implement** the components per the interfaces. No new unit tests are possible for JSX in this repo (no JSX test runner); the logic is covered by Task 4.
- [ ] **Step 2: Verify the bundle** — `docker compose logs webpack --tail 30` shows `compiled successfully` with no warnings for the changed files; `docker compose exec webpack npm test` still passes. State exactly what was and was not verified (no browser).
- [ ] **Step 3: Commit** (`feat(reactflow): structured read-only view of node attributes in the panel`).

---

### Task 6: Edit drawer and viewer wiring (React + templates)

**Files:**
- Create: `reactflow/src/common/EditDrawer.jsx`
- Modify: `reactflow/src/common/AttributePanel.jsx`, `reactflow/src/project-pipeline/ProjectPipelineViewer.jsx`, `reactflow/src/project-pipeline/index.jsx`, `reactflow/src/project-run-pipeline/ProjectRunPipelineViewer.jsx`, `reactflow/src/project-run-pipeline/index.jsx`, `pipes/project/templates/project-pipeline.html`, `pipes/project/templates/project-run-detail.html`
- Test: `pipes/project/tests/test_pipeline_templates.py` (new)

**Interfaces:**
- `EditDrawer({url, title, onApplied, onClose})`: fixed right drawer in a React portal on `document.body`, width `min(760px, 92vw)`, full height, backdrop, header (title + × button with `aria-label="Close"`), body = `<iframe title=… src={embedUrl(url)}>` filling the drawer. Closes on ×, backdrop click and `Escape`. A `window` `message` listener uses `isUpdateMessage(event, {origin: window.location.origin, source: iframeRef.current?.contentWindow})`; `type === 'applied'` -> `onApplied(data.entityPk, data.metadata)` then close; `type === 'cancel'` -> close. The listener is removed on unmount.
- `AttributePanel` new props: `updateUrls` (object kind -> URL, may contain `__pk__`), `onEntityUpdated(entityPk, metadata)`. In view mode with `fieldsState.ready && data.can_edit` and a non-null `updateUrlForNode(selectedNode, updateUrls)`, the Edit button opens `EditDrawer` instead of the legacy inline editor; on `onApplied` the panel calls `onEntityUpdated(entityPk, metadata)` and bumps `refreshKey`. Without `can_edit` the Edit button is not rendered for supported kinds; kinds without an update URL keep the legacy inline editor.
- Viewers: `ProjectPipelineViewer`/`ProjectRunPipelineViewer` receive `updateUrls` (new last parameter of `window.initProjectPipelineViewer(canvasEl, attrPanelEl, toolbarEl, projectMeta, updateUrls)` and `window.initProjectRunPipelineViewer(canvasEl, attrPanelEl, runMeta, toolbarEl, updateUrls)`), keep the root metadata in React state (`rootMeta`, initialised from `projectMeta` / `runMeta`, includes `_entity_pk`) and build `defaultNode` from that state. `onEntityUpdated(pk, metadata)` in the viewer: when `String(pk) === String(rootMeta._entity_pk)` set `rootMeta` to `{...metadata, _entity_pk: rootMeta._entity_pk}`; always call `handleNodeDataUpdated(pk, metadata)` (updates the canvas node whose id is `String(pk)` and the selected node). Pass the panel `refreshKey` through the existing re-render effect (add it to the effect's dependency list).
- Templates: `project-pipeline.html` passes `{project: "{% url 'project_update' entity.pk %}", project_run: "<url with __pk__>"}` built with `{% url 'project_run_update' entity.pk 987654321 %}` and `.replace('987654321', '__pk__')` in JS; `project-run-detail.html` passes `{project_run: "{% url 'project_run_update' entity.pk run_entity.pk %}"}`.

- [ ] **Step 1: Write failing tests** in `test_pipeline_templates.py`: GET `project_pipeline` (`entity_pipeline` URL name — check `pipes/project/urls.py`) as an Editor contains the `project_update` URL and the run URL pattern with the placeholder handled in the script, and the call has five arguments ending in the update-URLs object; GET `project_run_detail` as an Editor contains `project_run_update` URL for that run in the script; both pages still define `_entity_pk`; Viewer GET still 200.
- [ ] **Step 2: Run to verify failure** — `docker compose exec app python manage.py test pipes.project.tests.test_pipeline_templates --settings pipes.settings.local`.
- [ ] **Step 3: Implement** drawer, panel integration, viewer wiring, `index.jsx` signatures and the two templates.
- [ ] **Step 4: Verify** — the Django test passes; `docker compose logs webpack --tail 30` shows `compiled successfully`; `docker compose exec webpack npm test` passes; also run `pipes.project pipes.domain` (known failures only). Write down, in the report, a browser checklist for the user: (1) open `/project/<pk>/pipeline/`, panel shows sections; (2) Edit opens the drawer with the update page and no site chrome; (3) change a scenario, Review, Apply -> drawer closes, panel and canvas node update; (4) Esc and × close; (5) same on a run page and on a run node selected in the project pipeline; (6) a Viewer sees no Edit.
- [ ] **Step 5: Commit** (`feat(reactflow): edit drawer hosting the update page; viewers refresh after apply`).

---

### Task 7: Docs and full verification

**Files:**
- Modify: `docs/ADRs/0031-pipeline-panel-embedded-update.md` (Status `Accepted`, final facts), `docs/ADRs/0009-pipeline-viewer.md`, `docs/ADRs/0010-project-run-viewer.md`, `docs/ADRs/0015-update-impact-plan.md`, `docs/ADRs/0030-project-update-all.md`, `docs/claude/02-project-structures.md`, `CLAUDE.md`

- [ ] **Step 1: Update docs** to current facts: the panel view and drawer (ADR 0009/0010), the legacy editor now only for kinds without an update page and sending no `_` keys (ADR 0015), `?embed=1` mode, `xframe_options_sameorigin`, the done message and the `_`-key rule (ADR 0030), `domain/apis/EntityFieldsAPI.py` and the new templates/JS in CLAUDE.md's tree, module notes in `02-project-structures.md`, `reactflow/tests/` and `npm test`. Update each ADR's `**Updated:**` line; no change-history wording.
- [ ] **Step 2: Full verification** — `docker compose exec app python manage.py test pipes.domain pipes.project pipes.family pipes.config --settings pipes.settings.local` (only known failures), `docker compose exec app python manage.py check --settings pipes.settings.local`, `docker compose exec webpack npm test`, `docker compose logs webpack --tail 30` (compiled successfully).
- [ ] **Step 3: Commit** (`docs: ADR 0031 accepted; pipeline panel documented`).

---

## Self-review notes

- Spec coverage: descriptor API + serialiser + `_` keys + served kinds (Task 2); embed mode, framing, done message, stale redirect (Task 3); message acceptance rule and URL/view-model logic (Task 4); panel view and legacy view improvements (Task 5); drawer, wiring, root/canvas refresh, Edit hidden without `can_edit` (Task 6); ADR/docs (Tasks 1, 7). The spec's "node tests" are provided by `node --test` in Task 4 because the repo has no JS test runner.
- Calls beyond the spec: `npm test` script and `reactflow/tests/`; `entity-update-body.html` partial shared by the full and embed pages; the `done_template_name` hook; embed responses always framed same-origin; `can_edit` from the API is the only authority for showing Edit.
