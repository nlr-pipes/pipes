# ADR 0031 — Pipeline Node Panel: Structured View and Embedded Update Drawer

**Date:** 2026-11-30
**Updated:** 2026-11-30, 2026-12-01
**Status:** Accepted

---

## Context

The right-hand attribute panel (`reactflow/src/common/AttributePanel.jsx`) of the project pipeline
(`/project/<pk>/pipeline/`, `reactflow/src/project-pipeline/`) and the project run pipeline
(`/project/<pk>/runs/<run_pk>/`, `reactflow/src/project-run-pipeline/`) shows a node's metadata
(ADR 0009, ADR 0010) and opens the entity's update page to change it. Two constraints shape the design:

- **Widgets need the schema.** Fields of nested objects, lists of objects and enums are editable only with widgets
  derived from the kind's Pydantic schema, which the update pages (below) provide; the panel never edits metadata itself.
- **The panel is narrow.** It takes 35% of the page width, too little for rows of fields, and a plain key/value table
  of raw metadata cuts nested objects and shows lists of objects as a count.

The project, project run, team, model, model run, dataset and task update pages (ADR 0030: `project_update`, route `project/<pk>/update/`;
`project_run_update`, route `project/<project_pk>/runs/<run_pk>/update/`; `project_team_update`, route
`project/<project_pk>/teams/<team_pk>/update/`, ADR 0032; and `project_model_update`, route
`project/<project_pk>/models/<model_pk>/update/`, ADR 0033; and `project_model_run_update`, route
`project/<project_pk>/model-runs/<model_run_pk>/update/`, ADR 0034; and `project_dataset_update`, route
`project/<project_pk>/datasets/<dataset_pk>/update/`, ADR 0035; and `project_task_update`, route
`project/<project_pk>/tasks/<task_pk>/update/`, ADR 0036) edit every field of those kinds, with the same impact
review (ADR 0015). Their field tree comes from `build_entity_form_fields` in `pipes/domain/helpers/entity_form.py`,
which describes each field as a `FormField` (widget, label, value, display, children, rows). `VALIDATOR_MAP` in
`pipes/domain/helpers/entity_update.py` enables `project`, `project_run`, `team`, `model`, `model_run`, `dataset` and
`task`; those are the kinds that have an update page, and `supports_update(entity)` is true for exactly those kinds. The pages share
`pipes/domain/views/EntityUpdateBaseView.py`. Access follows `user_can_update` (Editor on the entity or on any owning
project).

Django's `XFrameOptionsMiddleware` is enabled (`pipes/settings/base.py:89`) with the default `DENY`, so no page can be
framed unless a view opts in.

The panel receives node data from `PipelineLoadAPI` and `ProjectRunLoadAPI`: each node's `data` is the entity metadata
plus a `_kind_label` key, the node id is the entity pk, and the root default node (`__project__` / `__run__`) gets its
`_entity_pk` from the page template. The panel sends no write request: a change is made on the update page, which
validates, plans and applies it (ADR 0030, ADR 0015).

---

## Decision

For every kind a pipeline draws (each has an update page), the panel renders a structured, schema-ordered view of the
entity, and its Edit button opens the update page itself in a drawer. The edit pattern, widgets, validation and impact rules are those of
ADR 0030 and ADR 0038 because the drawer hosts the same page. The panel shows no impact plan and no severity of its own:
the review step in the drawer lists the `info`, `warning` and `conflict` rows and holds the confirm checkbox for a plan
with a warning (ADR 0038 §6, §10).

### 1. Field descriptor API

`GET /api/entity/<pk>/fields/` (URL name `api_entity_fields`, `pipes/domain/apis/EntityFieldsAPI.py`, route in
`pipes/domain/urls.py`; session or API-key authentication like the other APIs) returns:

```
{entity_id, kind, kind_label, name, can_edit, stage, stage_label, fields}
```

`fields` is the serialised `build_entity_form_fields` tree for the entity's current metadata. Each field is a dict
`{name, label, widget, value, display, required, help, choices, children, rows}`; `choices` lists the values of a `select` widget (an enum field) and is empty for every other widget; `value` is JSON-safe (the missing-value
sentinel is `null`).
`field_to_dict(FormField) -> dict` and `fields_to_dicts(fields) -> list[dict]` live next to the builder in
`entity_form.py`. Top-level keys that start with `_` are not emitted (§6). `name` is the metadata `name`, falling back
to the entity's name.

The endpoint checks, in this order:

1. The entity does not exist: 404.
2. `supports_update(entity)` is false: 404 `{"error": "Not found."}`. Only the kinds in `VALIDATOR_MAP` are served
   (`project`, `project_run`, `team`, `model`, `model_run`, `dataset` and `task`), so the catalog kinds return 404 even though
   a schema exists for them. A kind joins the endpoint when ADR 0030 adds it to `VALIDATOR_MAP`.
3. The entity has no current version: 404.
4. `user_can_update(user, entity, min_level=1)` is false: 403. Level 1 is a Viewer on the entity or on any owning
   project, or a superuser.

`can_edit` is `user_can_update(user, entity, min_level=3)`. `stage` (`planning`, `in_progress` or `complete`) and
`stage_label` ("Planning", "In Progress", "Complete") come from `stage_context(entity)` (ADR 0037) and are `null` for a
kind that has no stage (a team).

### 2. Panel view mode

`AttributePanel` fetches the descriptors for the selected node when the node's kind has an update page. The entity pk
is the numeric node id of a canvas node; the default root node (`__project__` / `__run__`) uses `data._entity_pk`. The viewer passes a map of update
URL templates per kind (§5), and a kind present in that map is a served kind. A `FieldsView` component renders the
descriptors:

- an "Overview" block lists every scalar field (text, textarea, number, date, checkbox, select) as a label/value row; an
  empty value shows as "—", a date that is a bare date or a midnight timestamp shows as `YYYY-MM-DD` and any other date
  text shows whole, and a value that is a single `http://` or `https://` URL is a link opening in a new tab with
  `rel="noopener noreferrer"` (in every cell, list item and row of the view);
- every label of the view (Overview rows, section titles, pairs, table columns and nested `Parent: Child` pairs) is the
  field name with its underscores shown as spaces and its first letter capitalised, as in the server-rendered detail pages
  (ADR 0033 §3); the descriptors' `label` (the schema title) is not shown here, and the Overview label cell wraps long
  words;
- one collapsible section per remaining field renders by widget: `group` as label/value rows (a nested group is
  flattened as `Parent: Child`), `rows` as a compact table with one column per sub-field (a nested group in a cell
  becomes one `label: value` line per field, a nested rows field one `label: value, label: value` line per row, with no
  indentation), `list` as a one-column striped table (one value per row), `dict` as key/value rows with nested values formatted recursively, `json` and
  `readonly` as the formatted value;
- section headers show an item-count badge for collections (`rows`, `list`, and `dict`/`json`/`readonly` values that
  are objects or arrays); a `group` is one nested object, so its section (for example Owner) has no badge. Sections
  are expanded by default except those with more than 5 rows;
- order is scalars first, then schema order.

The panel header shows the entity's stage as a badge beside its name (`StageBadge.jsx`; `stageBadge` in `panelLogic.js`
maps `stage` to the text and colours Planning grey `#626D72`, In Progress blue `#0079C2` and Complete green `#7DA544`,
the same colours as the server-rendered badge, and returns nothing for a missing or unknown stage). The badge comes from
the fetched descriptors, so it is absent while they load for the first time and after a fetch error, and it follows
`refreshTick` after an applied update.

While the descriptors load for the first time, and on a fetch error, the panel shows the metadata view of
`ReadOnlyFields`. A refetch for the same entity keeps the previous descriptors on screen. `ReadOnlyFields` is a
read-only view whose `renderValue` expands nested objects and lists of objects, indented and without truncation, and
hides `_`-prefixed keys. A node of a kind without an update page uses it and has no Edit button.

### 3. Edit drawer and message contract

For a served kind with `can_edit`, the panel's Edit button opens `EditDrawer`: a fixed right-hand drawer rendered in a
portal on `document.body`, `min(1100px, 94vw)` wide, with a backdrop, a header (kind label, name and a close button) and
a body that is an `<iframe>` whose `src` is the kind's update URL plus `embed=1` (`embedUrl` appends `&embed=1` to a
URL that already has a query). The backdrop and drawer sit at z-index 1060 and 1061, above the assistant panel, Bootstrap
modals and the canvas. The drawer closes on the close button, a backdrop click and Esc pressed while focus is outside
the iframe (a key pressed inside the embedded page does not reach the host document). Its listeners exist only while it
is mounted.

The Edit button appears for a served kind only when the fetched descriptors report `can_edit` and the viewer's update
URL map has the node's kind with a numeric entity pk; `can_edit` from the API is the only authority, and a user without
it sees the view with no Edit button. A node of a kind without an update page shows no Edit button.

The update page and the drawer communicate by `postMessage`. Every message has the shape
`{source: 'pipes-entity-update', type, ...}`:

| `type` | Extra fields | Sent when |
|---|---|---|
| `applied` | `entityPk`, `metadata` | An Apply succeeds. |
| `cancel` | none | The user presses Cancel in the embedded page. |

The sender posts to `window.parent` with `targetOrigin = window.location.origin`. The drawer accepts a message only
when all of these hold, and ignores anything else: an iframe window exists, `event.origin === window.location.origin`,
`event.source === iframe.contentWindow`, `event.data` is an object and `data.source === 'pipes-entity-update'`. An
`applied` message also needs a non-empty `entityPk` and an object `metadata`. The checks live in `updateMessageAction`
in `reactflow/src/common/panelLogic.js`.

On `applied` the drawer closes and every place that shows the entity refreshes without a page reload: the panel
bumps `refreshTick`, which refetches its descriptors; the viewer keeps the root metadata (`projectMeta` / `runMeta`,
with its `_entity_pk`) in React state, and sets it when `entityPk` matches the root's `_entity_pk`, so the default
root node and its header update in place; and `handleNodeDataUpdated` runs with the entity pk, so the canvas node
whose id is `String(entityPk)` and the panel's selected node show the new metadata. The viewer also dispatches a
`pipes:entity-updated` window event (`detail: {entityPk, metadata}`); the run page listens for it and rewrites the
server-rendered run title, description and delete-confirmation name as text. On every such event it also reads the run's
descriptors again (`api_entity_fields` of the run) and sets the header stage badge's `data-stage` and text, because an
update to a model below the run can change the run's stage. The panel bumps `refreshTick` on every
drawer close (an `applied` message, ×, backdrop, Esc and `cancel` alike), so an Apply that was in flight when the
drawer was dismissed still shows. Closing the drawer by any means discards unapplied edits without a prompt.

### 4. Embed mode of the update pages

`embed=1` in the query string (GET) or the form (POST) of an `EntityUpdateBaseView` page selects the view's
`embed_template_name` and decorates every response of that request, redirects included, with
`xframe_options_sameorigin`, which sends `X-Frame-Options: SAMEORIGIN`. A view that sets no `embed_template_name`
answers an embed request with 404. `ProjectUpdateView` and `ProjectRunUpdateView` set it to
`entity-update-embed.html`. A response without `embed=1` keeps `X-Frame-Options: DENY`, so only the embedded update
page can be framed, and only by the same origin.

- `embed-base.html` is a minimal standalone document: Bootstrap CSS and JS, Font Awesome, `css/base.css` (which keeps
  corners square) and `myproject.css`, with no navbar, sidebar, breadcrumbs or assistant panel. The page scripts are
  `js/entity-update.js` (the form's rows, lists and dicts) and `js/entity-update-embed.js` (the Cancel message).
- `entity-update-embed.html` extends it and includes `partials/entity-update-body.html`, the edit/review body that
  `entity-update.html` includes too, so both pages share the field partial `partials/entity-form-field.html`, the
  impact plan with its severity badges and confirm checkbox, validation errors, the stale-form message and the Apply modal. In embed mode the form is one column, with
  each top-level group, rows, list, dict and json field in a collapsible `<details>` section, and a sticky bottom action
  bar (Review changes, Back to edit, Apply, Cancel).
- `embed=1` is carried through every request of the flow: each form holds a hidden `embed` input, so review, edit,
  apply and every error re-render stay embedded.
- A successful Apply in embed mode renders the view's `done_template_name` (default `entity-update-done.html`) with
  `entity_pk` and the saved metadata, with no flash message and no redirect. Its script posts the `applied` message
  (§3) to `window.parent`. The Cancel button in embed mode (`data-embed-cancel`) posts the `cancel` message. A stale-form
  refusal redirects to the same path with `?embed=1`.

### 5. Viewer wiring

The Django pipeline templates (`project-pipeline.html`, `project-run-detail.html`) pass the update URL templates to
the viewers as a last argument of `initProjectPipelineViewer` / `initProjectRunPipelineViewer`, built with `{% url %}`:
the project pipeline passes
`{project: '/project/<pk>/update/', project_run: '/project/<pk>/runs/__pk__/update/',
team: '/project/<pk>/teams/__pk__/update/', model: '/project/<pk>/models/__pk__/update/',
model_run: '/project/<pk>/model-runs/__pk__/update/', dataset: '/project/<pk>/datasets/__pk__/update/',
task: '/project/<pk>/tasks/__pk__/update/'}`, where `__pk__` stands for the run's, team's, model's, model run's,
dataset's or task's entity pk, and `AttributePanel.jsx` serves the kinds in `FIELDS_KINDS` (`project`, `project_run`,
`team`, `model`, `model_run`, `dataset`, `task`). The run pipeline passes
`{project_run: '/project/<pk>/runs/<run_pk>/update/', model: '/project/<pk>/models/__pk__/update/',
model_run: '/project/<pk>/model-runs/__pk__/update/'}`, so a model node of the run pipeline opens `project_model_update`
(the run pipeline renders model nodes only, so its `model_run` entry is not used there, and it passes no `dataset` or
`task` entry). `ProjectPipelineViewer.jsx` and `ProjectRunPipelineViewer.jsx`
forward the map to `AttributePanel` as the `updateUrls` prop. The node's kind is the node `type` (`project`,
`project_run`, and so on); a kind absent from the map uses `ReadOnlyFields` and shows no Edit button.

### 6. UI-only keys are never persisted

A top-level metadata key that starts with `_` is reserved for UI use (`_entity_pk`, `_kind_label`). In
`pipes/domain/helpers/entity_update.py`, `apply_update`, `plan_update` and `plan_changes` drop such keys from the
proposed metadata before comparing, planning, validating and saving, for every kind and every caller (the update form), through `strip_ui_keys(metadata)` (top-level keys only; nested keys are untouched). The review
step's field validation runs on the dict read from the form, which can still carry a stored `_` key; the schema
ignores it. A stored
`_`-prefixed key is therefore removed by the next successful apply, and such keys are neither counted as changes nor
shown as attributes in the panel view. A metadata key starting with `_` is reserved for every kind.

### 7. Persistence

No migration. Metadata stays JSON in place on the current `EntityVersion`.

---

## Alternatives Considered

- **Rebuild the editor in React from the descriptor API.** One page and no iframe, but every widget and edge case
  (identity round trip, list, dict and JSON parsing, rows) exists twice, in Python and in JavaScript, and the two copies
  drift. Rejected.
- **An editor inside the panel that picks widgets from stored values.** Lists of objects and deep objects stay
  uneditable and nothing validates against the schema. Rejected.
- **Relax framing protection site-wide.** Rejected: only the embedded update page opts in, through the per-view
  decorator, and only for the same origin.
- **Refresh by polling or by reloading the page after Apply.** Rejected: a same-origin `postMessage` carries the new
  metadata and updates the canvas, panel and root node in place.
- **A React-side guess for the view's field order and labels.** Rejected: the descriptor API gives one source of truth
  for order, labels and widgets, shared with the update form.

---

## Consequences

- A project, project run, team, model, model run, dataset or task node shows every schema field readably, and edits it with the same widgets, validation and
  impact review as the update page, by construction.
- A node of a kind that ADR 0030 has not enabled shows the read-only `ReadOnlyFields` view with no Edit button; the kind
  joins the descriptor API and the drawer when ADR 0030 enables it.
- The panel, the canvas and the root node never write metadata; the update page's review step and `apply_update` are the
  only path that validates, plans and applies a change.
- The update page's CSS and JavaScript must work standalone inside an iframe, with no dependency on `base.html`.
- The embedded page maintains a second template (`entity-update-embed.html`) beside `entity-update.html`; both include
  the same field partial.
- The drawer has no unsaved-change guard: closing it discards edits that were not applied.
- The frontend has no browser test runner. Pure logic (field tree to view model, message acceptance rule, URL template
  fill, root metadata update) lives in `reactflow/src/common/panelLogic.js` and is checked by `node --test` scripts in
  `reactflow/tests/`, run with `npm test` (`docker compose exec webpack npm test`); `FieldsView.jsx` and
  `EditDrawer.jsx` are rendered to static markup in those tests. A Webpack build and a manual browser walk-through
  verify the rest.
- `static/bundles/projectPipeline.js` and `static/bundles/projectRunPipeline.js` are committed production builds
  (`npm run build`); a change under `reactflow/src/` is followed by a rebuild.
- A metadata key starting with `_` is reserved for every kind.

---

## Related

- ADR 0009, ADR 0010 — Pipeline viewers and the shared attribute panel
- ADR 0015 — Entity attribute update with impact plan
- ADR 0038 — Update policies: field types, stage rules and impact severity
- ADR 0030 — Entity update for project, project run, model, model run, dataset and task (the page the drawer hosts)
- ADR 0033 — Model pages (the model update page and the model node in both pipelines)
- ADR 0034 — Model run pages (the model run update page and the model run node in the project pipeline)
- ADR 0035 — Dataset pages (the dataset update page and the dataset node in the project pipeline)
- ADR 0036 — Task pages (the task update page, the `select` widget and the task node in the project pipeline)
