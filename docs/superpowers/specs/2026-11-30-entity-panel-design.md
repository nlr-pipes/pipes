# Pipeline Node Panel: Structured View and Embedded Update Drawer — Design

## Intent & why

The right-hand attribute panel of the project pipeline (`/project/<pk>/pipeline/`) and the project run pipeline
(`/project/<pk>/runs/<run_pk>/`) is hard to use with real data:

- **View mode** (`reactflow/src/common/AttributePanel.jsx`, `renderValue`) cuts a nested object to 60 characters of JSON
  (the `owner` row) and shows a list of objects as "4 items" (scenarios, milestones, requirements): the user cannot see
  the content.
- **Edit mode** (`RecursiveFieldEditor`) guesses widgets from stored values: a list of objects is "(read-only)", deeper
  objects are JSON text, nothing knows the schema. Most project and project-run fields cannot be edited.
- The panel is 35% of the page wide, too narrow for rows of fields.

The project and project run **update forms** (ADR 0030) already edit every field, with the same impact review. The user
wants the panel to use the same edit pattern, in a layout suited to a narrow panel, and a readable view of all
attributes.

## Goals

- Panel **view mode** for `project` and `project_run` nodes shows every schema field, structured: scalar fields together,
  and each owner/scenarios/milestones/requirements/assumptions/topology… as a readable section (label/value pairs,
  lists, small tables), nothing truncated.
- **Edit** for those nodes opens a wide drawer over the canvas that hosts the real update page (edit → Review with
  impact plan → Apply). The edit pattern, widgets, validation and rules are exactly those of ADR 0030, because it is the
  same page.
- After Apply, the drawer closes and the canvas node and the panel show the new metadata without a page reload.
- UI-only keys (`_entity_pk`, `_kind_label`, and any top-level key starting with `_`) are never persisted and never shown
  as attributes.
- Other node kinds (model, model run, dataset, task) keep the existing panel editor; their **view** is improved too
  (nested objects and lists of objects are expanded read-only instead of truncated).

## Non-goals

- No new update form for `model`, `model_run`, `dataset`, `task` (later ADR 0030 steps; they then join this mechanism).
- No React reimplementation of the form widgets.
- No change to the edge (handoff) panel, to layout/save of the diagram, or to impact rules.
- No unsaved-change guard when the drawer is closed.

## Anti-goals

- A second copy of widget parsing/validation in JavaScript (the failure the old editor shows).
- Weakening framing protection site-wide: only the embedded update page may be framed, and only by the same origin.
- Persisting `_`-prefixed UI keys in metadata (existing stored ones are tolerated and dropped on the next save).

## Constraints & findings

- The form builder `pipes/domain/helpers/entity_form.py` already produces a field tree (`FormField`: widget, label,
  value, display, children, rows) for any enabled kind; `VALIDATOR_MAP` in `pipes/domain/helpers/entity_update.py`
  enables `project` and `project_run`. Update pages: `project/<pk>/update/` (`project_update`) and
  `project/<project_pk>/runs/<run_pk>/update/` (`project_run_update`), base class
  `pipes/domain/views/EntityUpdateBaseView.py`, template `pipes/project/templates/entity-update.html` (includes the
  project left sidebar and breadcrumbs). Access: `user_can_update` (Editor on the entity or any owning project).
- `XFrameOptionsMiddleware` is on (`pipes/settings/base.py:89`) with the Django default `DENY`, so the update page cannot
  be framed today. Django's `xframe_options_sameorigin` decorator allows same-origin framing per view.
- The panel gets node data from `PipelineLoadAPI` / `ProjectRunLoadAPI`: `data = metadata + _kind_label`, node id = entity
  pk; the root default node (`__project__` / `__run__`) gets `_entity_pk` from the template. The panel posts to
  `/api/pipeline/impact/<pk>/` and `/api/pipeline/apply/<pk>/` (ImpactAnalyzeAPI/ImpactApplyAPI).
- `handleApply` posts the whole draft, so `_kind_label` / `_entity_pk` reach `apply_update` and are stored as extras
  today (also for projects).
- Webpack bundles (`static/bundles/`) are prebuilt and committed; the `webpack` container rebuilds them; there is no JS test runner in
  `reactflow/package.json`.
- CLAUDE.md: helpers live in `helpers/`; every confirmation is a centered modal; square corners; new decisions need an
  ADR before implementation; docs state the current system.

## Approaches considered

1. **Drawer hosts the real update page (chosen).** Same edit pattern by construction; React only renders the view and a
   frame. Cost: an embed variant of the update page, a postMessage handshake, same-origin framing on that page only.
2. **Rebuild the editor in React from a descriptor API.** One page, no iframe, but every widget and edge case
   (identity round trip, list/dict/JSON parsing, rows) exists twice. Rejected.
3. **Widen the existing editor.** Leaves lists of objects and deep objects uneditable. Rejected.

## Design

### 1. Descriptor API for the view
`GET /api/entity/<pk>/fields/` (name `api_entity_fields`; `pipes/domain/apis/EntityFieldsAPI.py`, route in
`pipes/domain/urls.py`; session or API-key auth like the other APIs). It returns
`{entity_id, kind, kind_label, name, can_edit, fields}`, where `fields` is the serialised `build_entity_form_fields`
tree for the entity's current metadata (`FormField` → dict: `name, label, widget, value, display, children, rows`;
`value` is JSON-safe, the missing-value sentinel becomes `null`; top-level keys starting with `_` are not emitted).
Permission: `user_can_update(user, entity, min_level=1)` (Viewer on the entity or any owning project; superuser), 403
otherwise, 404 for a kind that has no update page, i.e. `resolve_validator(entity) is None` (only the kinds in
`VALIDATOR_MAP` are served: today `project` and `project_run`; model, model run, dataset, task, team and the catalog kinds
return 404 even though a schema exists for them). `can_edit` is
`user_can_update(..., min_level=3)`. A serialiser function `field_to_dict(FormField) -> dict` lives next to the builder
in `entity_form.py`.

### 2. Panel view mode (React)
`AttributePanel` fetches the descriptors for the selected node (entity pk = `data._entity_pk` or `node.id`; the default
root node uses its `_entity_pk`) when the node's kind is one with an update page (the viewer passes a map of update-page
URL templates per kind, below). A `FieldsView` component renders them:
- an "Overview" block with all scalar fields (text, textarea, number, date, checkbox) as label/value rows (dates as
  `YYYY-MM-DD`, empty as "—");
- one collapsible section per `group` (label/value rows), `rows` (compact table: one column per sub-field; nested rows
  collapse into the cell as an indented list), `list` (bulleted), `dict` (key: value rows, nested values formatted
  recursively), `json` (formatted value), `readonly` (formatted value);
- section headers show the item count; sections are expanded by default except long ones (more than 5 rows).
While loading it shows the existing view; on error it falls back to the improved legacy view. Kinds with no update page
use the legacy `ReadOnlyFields`, whose `renderValue` is changed to expand nested objects and arrays of objects
(read-only, indented, no truncation).

### 3. Edit drawer (React)
For supported kinds with `can_edit`, the panel's Edit button opens `EditDrawer`: a fixed right-hand drawer rendered in a
portal on `document.body`, width `min(760px, 92vw)`, backdrop, header (kind label + name, close ×), body = an `<iframe>`
whose `src` is the kind's update URL + `?embed=1`. It closes on ×, backdrop click and Esc. It listens for `message`
events and accepts only events with `event.origin === window.location.origin`, `event.source === iframe.contentWindow`
and `data.source === 'pipes-entity-update'`:
- `{type: 'applied', entityPk, metadata}` → close the drawer, then refresh every place that shows the entity: the
  panel's descriptors are refetched; the viewer keeps the root metadata (`projectMeta` / `runMeta`, with its
  `_entity_pk`) in React state instead of reading the static template prop and replaces it when `entityPk` matches the
  root's `_entity_pk`, so the default root node (`__project__` / `__run__`, shown when nothing is selected) and its header
  update in place; `handleNodeDataUpdated` is called with the entity pk so the canvas node whose id is `String(entityPk)`
  (the real project node in the project pipeline) and the panel's selected node are updated too;
- `{type: 'cancel'}` → close the drawer.
The legacy inline Edit remains only for kinds without an update page.

### 4. Embedded update page (Django)
- `?embed=1` on any `EntityUpdateBaseView` page selects `embed_template_name` (default `entity-update-embed.html`,
  overridable like `template_name`) and decorates the response with `xframe_options_sameorigin`; non-embed responses are
  unchanged (still `DENY`).
- `embed-base.html` is a minimal standalone document (Bootstrap CSS/JS, Font Awesome, `myproject.css`, the existing form JS;
  no navbar, sidebar, breadcrumbs or assistant panel). `entity-update-embed.html` extends it, includes the same
  `partials/entity-form-field.html`, and lays the form out in a single column with each top-level group/rows/list/dict/json
  field in a collapsible `<details>` section and a sticky bottom action bar (Review changes / Back to edit / Apply /
  Cancel). The impact plan, errors and the Apply modal use the same markup and rules as the full page.
- `embed=1` is carried through every request of the flow (a hidden `embed` input in each form), so all re-renders stay
  embedded.
- On a successful Apply in embed mode the view renders `entity-update-done.html` (no redirect, no flash message): a tiny
  page whose script posts `{source: 'pipes-entity-update', type: 'applied', entityPk, metadata}` to
  `window.parent` with `targetOrigin = window.location.origin`. **Cancel** in embed mode is a button that posts
  `{type: 'cancel'}` the same way. A stale-form refusal keeps its message inside the embedded page.

### 5. Viewer wiring
The Django pipeline templates pass the update URL templates to the viewers, e.g. project pipeline:
`{project: '/project/133/update/', project_run: '/project/133/runs/__pk__/update/'}`; run pipeline:
`{project_run: '/project/133/runs/134/update/'}` (built with `{% url %}`). `ProjectPipelineViewer.jsx` /
`ProjectRunPipelineViewer.jsx` forward it to `AttributePanel` (`updateUrls` prop). The node's kind comes from the node
`type` (`project`, `project_run`, …).

### 6. UI-only keys are never persisted
`pipes/domain/helpers/entity_update.py`: `apply_update` and `plan_update` / `plan_changes` drop top-level keys that start
with `_` from the proposed metadata before comparing, planning, validating and saving (a stored `_entity_pk` is therefore
removed on the next successful apply). The legacy panel editor also omits `_`-prefixed keys from its request bodies and
hides them from its tables.

### 7. Tests and docs
- Backend: descriptor API (permission matrix incl. project-level Viewer, 404 for unsupported kinds, serialisation of
  nested rows/lists/dicts, `_` keys absent, `can_edit`); embed mode (no chrome, `X-Frame-Options: SAMEORIGIN` only on embed
  responses, `embed` field persisted through review/edit/apply and error re-renders, done page payload and escaping,
  cancel button, stale-form message); `_` keys dropped on apply for the form and both APIs, not counted as changes.
- Frontend: no test runner exists, so pure logic (field-tree → view model, message acceptance rule, URL template fill)
  lives in small modules exercised by node scripts recorded in the task reports, plus a successful Webpack build; a
  manual browser walk-through is part of the final verification.
- Docs: new ADR 0031 (this design, current-system wording); updates to ADR 0009/0010 (viewer panel), ADR 0015, ADR 0030,
  `docs/claude/02-project-structures.md`, CLAUDE.md tree.

## My calls (marked so they can be corrected)
- The descriptor API serves exactly the kinds in `VALIDATOR_MAP` (those with an update page).
- After Apply the root default node is refreshed in place from viewer state, and the matching canvas node is updated as well.
- Drawer width `min(760px, 92vw)`; sections collapsible; sections with more than 5 rows start collapsed.
- postMessage over `iframe` (same-origin) rather than polling or reloading the page.
- The `_`-key rule applies to every kind through `apply_update` (a metadata key starting with `_` is reserved).
- Panel view uses the descriptor API (one source of truth for field order and labels) rather than a React-side guess.
- ADR number 0031.

## Left to the builder
- Exact CSS and spacing, icons, section ordering inside the view beyond "scalars first, then schema order".
- Whether the drawer is a `<dialog>` or a positioned `<div>`; focus management details.
- Module layout of the new React files under `reactflow/src/common/`.
