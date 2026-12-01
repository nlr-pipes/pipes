# ADR 0031 — Pipeline Node Panel: Structured View and Embedded Update Drawer

**Date:** 2026-11-30
**Updated:** 2026-11-30
**Status:** Proposed

---

## Context

The right-hand attribute panel (`reactflow/src/common/AttributePanel.jsx`) of the project pipeline
(`/project/<pk>/pipeline/`, `reactflow/src/project-pipeline/`) and the project run pipeline
(`/project/<pk>/runs/<run_pk>/`, `reactflow/src/project-run-pipeline/`) shows and edits a node's metadata
(ADR 0009, ADR 0010). With real data it has three weaknesses:

- **The view hides content.** A nested object is cut to 60 characters of JSON (the `owner` row) and a list of objects
  is shown as a count ("4 items" for scenarios, milestones or requirements), so the user cannot read it.
- **The editor guesses from stored values.** `RecursiveFieldEditor` picks widgets from the value it finds: a list of
  objects is read-only, deeper objects are JSON text, and nothing knows the schema. Most project and project run
  fields cannot be edited.
- **The panel is narrow.** It takes 35% of the page width, too little for rows of fields.

The project and project run update pages (ADR 0030: `project_update`, route `project/<pk>/update/`, and
`project_run_update`, route `project/<project_pk>/runs/<run_pk>/update/`) already edit every field of those two kinds,
with the same impact review (ADR 0015). Their field tree comes from `build_entity_form_fields` in
`pipes/domain/helpers/entity_form.py`, which describes each field as a `FormField` (widget, label, value, display,
children, rows). `VALIDATOR_MAP` in `pipes/domain/helpers/entity_update.py` enables `project` and `project_run`; those
are the kinds that have an update page. The pages share `pipes/domain/views/EntityUpdateBaseView.py`. Access follows
`user_can_update` (Editor on the entity or on any owning project).

Django's `XFrameOptionsMiddleware` is enabled (`pipes/settings/base.py:89`) with the default `DENY`, so no page can be
framed unless a view opts in.

The panel receives node data from `PipelineLoadAPI` and `ProjectRunLoadAPI`: each node's `data` is the entity metadata
plus a `_kind_label` key, the node id is the entity pk, and the root default node (`__project__` / `__run__`) gets its
`_entity_pk` from the page template. The panel posts changes to `ImpactAnalyzeAPI`
(`/api/pipeline/impact/<pk>/`) and `ImpactApplyAPI` (`/api/pipeline/apply/<pk>/`).

---

## Decision

For the kinds that have an update page, the panel renders a structured, schema-ordered view of the entity, and its Edit
button opens the update page itself in a drawer. The edit pattern, widgets, validation and impact rules are those of
ADR 0030 because the drawer hosts the same page.

### 1. Field descriptor API

`GET /api/entity/<pk>/fields/` (URL name `api_entity_fields`, `pipes/domain/apis/EntityFieldsAPI.py`, route in
`pipes/domain/urls.py`; session or API-key authentication like the other APIs) returns:

```
{entity_id, kind, kind_label, name, can_edit, fields}
```

`fields` is the serialised `build_entity_form_fields` tree for the entity's current metadata. Each field is a dict
`{name, label, widget, value, display, children, rows}`; `value` is JSON-safe (the missing-value sentinel is `null`).
`field_to_dict(FormField) -> dict` lives next to the builder in `entity_form.py`. Top-level keys that start with `_`
are not emitted (§6).

Only the kinds in `VALIDATOR_MAP` are served, that is, the kinds that have an update page (`project` and
`project_run`). The endpoint answers 404 when `resolve_validator(entity)` is `None`, so model, model run, dataset, task,
team and the catalog kinds return 404 even though a schema exists for them. A kind joins the endpoint when ADR 0030 adds
it to `VALIDATOR_MAP`.

Permission: `user_can_update(user, entity, min_level=1)` (a Viewer on the entity or on any owning project, or a
superuser); 403 otherwise. `can_edit` is `user_can_update(user, entity, min_level=3)`.

### 2. Panel view mode

`AttributePanel` fetches the descriptors for the selected node when the node's kind has an update page. The entity pk
is `data._entity_pk`, or the node id; the default root node uses its `_entity_pk`. The viewer passes a map of update
URL templates per kind (§5), and a kind present in that map is a served kind. A `FieldsView` component renders the
descriptors:

- an "Overview" block lists every scalar field (text, textarea, number, date, checkbox) as a label/value row; dates
  show as `YYYY-MM-DD` and an empty value as "—";
- one collapsible section per remaining field renders by widget: `group` as label/value rows, `rows` as a compact
  table with one column per sub-field (nested rows collapse into the cell as an indented list), `list` as bullets,
  `dict` as key/value rows with nested values formatted recursively, `json` and `readonly` as the formatted value;
- section headers show the item count; sections are expanded by default except those with more than 5 rows;
- order is scalars first, then schema order.

While the descriptors load, the panel shows the legacy view; on a fetch error it shows the legacy view as well. Nodes
of a kind without an update page (model, model run, dataset, task) use the legacy `ReadOnlyFields`, whose `renderValue`
expands nested objects and arrays of objects read-only, indented and without truncation, and keep the legacy inline
editor. The legacy editor omits `_`-prefixed keys from its request bodies and hides them from its tables.

### 3. Edit drawer and message contract

For a served kind with `can_edit`, the panel's Edit button opens `EditDrawer`: a fixed right-hand drawer rendered in a
portal on `document.body`, `min(760px, 92vw)` wide, with a backdrop, a header (kind label, name and a close button) and
a body that is an `<iframe>` whose `src` is the kind's update URL plus `?embed=1`. The drawer closes on the close
button, a backdrop click and Esc.

The update page and the drawer communicate by `postMessage`. Every message has the shape
`{source: 'pipes-entity-update', type, ...}`:

| `type` | Extra fields | Sent when |
|---|---|---|
| `applied` | `entityPk`, `metadata` | An Apply succeeds. |
| `cancel` | none | The user presses Cancel in the embedded page. |

The sender posts to `window.parent` with `targetOrigin = window.location.origin`. The drawer accepts a message only
when `event.origin === window.location.origin`, `event.source === iframe.contentWindow` and
`data.source === 'pipes-entity-update'`; anything else is ignored.

On `applied` the drawer closes and every place that shows the entity refreshes without a page reload: the panel
refetches its descriptors; the viewer keeps the root metadata (`projectMeta` / `runMeta`, with its `_entity_pk`) in
React state, and sets it when `entityPk` matches the root's `_entity_pk`, so the default root node and its header
update in place; and `handleNodeDataUpdated` runs with the entity pk, so the canvas node whose id is
`String(entityPk)` and the panel's selected node show the new metadata. On `cancel` the drawer closes. Closing the
drawer by any means discards unapplied edits without a prompt.

### 4. Embed mode of the update pages

`?embed=1` on any `EntityUpdateBaseView` page selects `embed_template_name` (default `entity-update-embed.html`,
overridable like `template_name`) and decorates that response with `xframe_options_sameorigin`. A response without
`embed=1` keeps `X-Frame-Options: DENY`, so only the embedded update page can be framed, and only by the same origin.

- `embed-base.html` is a minimal standalone document: Bootstrap CSS and JS, Font Awesome, `myproject.css` and the
  existing form JavaScript, with no navbar, sidebar, breadcrumbs or assistant panel.
- `entity-update-embed.html` extends it and includes the same `partials/entity-form-field.html` as the full page. It
  lays the form out in one column, with each top-level group, rows, list, dict and json field in a collapsible
  `<details>` section, and a sticky bottom action bar (Review changes, Back to edit, Apply, Cancel). The impact plan,
  validation errors, the stale-form message and the Apply modal use the same markup and rules as the full page.
- `embed=1` is carried through every request of the flow: each form holds a hidden `embed` input, so review, edit,
  apply and every error re-render stay embedded.
- A successful Apply in embed mode renders `entity-update-done.html` instead of redirecting, with no flash message. Its
  script posts the `applied` message (§3) to `window.parent`. The Cancel button in embed mode posts the `cancel`
  message.

### 5. Viewer wiring

The Django pipeline templates pass the update URL templates to the viewers, built with `{% url %}`: the project
pipeline passes `{project: '/project/<pk>/update/', project_run: '/project/<pk>/runs/__pk__/update/'}`, where `__pk__`
stands for the run's entity pk; the run pipeline passes `{project_run: '/project/<pk>/runs/<run_pk>/update/'}`.
`ProjectPipelineViewer.jsx` and `ProjectRunPipelineViewer.jsx` forward the map to `AttributePanel` as the `updateUrls`
prop. The node's kind is the node `type` (`project`, `project_run`, and so on); a kind absent from the map uses the
legacy panel.

### 6. UI-only keys are never persisted

A top-level metadata key that starts with `_` is reserved for UI use (`_entity_pk`, `_kind_label`). In
`pipes/domain/helpers/entity_update.py`, `apply_update`, `plan_update` and `plan_changes` drop such keys from the
proposed metadata before comparing, planning, validating and saving, for every kind and every caller (the update form
and both impact APIs). A stored `_`-prefixed key is therefore removed by the next successful apply, and such keys are
neither counted as changes nor shown as attributes in the panel view.

### 7. Persistence

No migration. Metadata stays JSON in place on the current `EntityVersion`.

---

## Alternatives Considered

- **Rebuild the editor in React from the descriptor API.** One page and no iframe, but every widget and edge case
  (identity round trip, list, dict and JSON parsing, rows) exists twice, in Python and in JavaScript, and the two copies
  drift. Rejected.
- **Widen the legacy panel editor.** Lists of objects and deep objects remain uneditable and nothing validates against
  the schema. Rejected.
- **Relax framing protection site-wide.** Rejected: only the embedded update page opts in, through the per-view
  decorator, and only for the same origin.
- **Refresh by polling or by reloading the page after Apply.** Rejected: a same-origin `postMessage` carries the new
  metadata and updates the canvas, panel and root node in place.
- **A React-side guess for the view's field order and labels.** Rejected: the descriptor API gives one source of truth
  for order, labels and widgets, shared with the update form.

---

## Consequences

- A project or project run node shows every schema field readably, and edits it with the same widgets, validation and
  impact review as the update page, by construction.
- Model, model run, dataset and task nodes keep the legacy inline editor, with an improved read-only view; each joins
  the descriptor API and the drawer when ADR 0030 enables its kind.
- The update page's CSS and JavaScript must work standalone inside an iframe, with no dependency on `base.html`.
- The embedded page maintains a second template (`entity-update-embed.html`) beside `entity-update.html`; both include
  the same field partial.
- The drawer has no unsaved-change guard: closing it discards edits that were not applied.
- A frontend test runner does not exist; pure logic (field tree to view model, message acceptance rule, URL template
  fill) lives in small modules checked by node scripts, and a Webpack build plus a manual browser walk-through verify
  the rest.
- A metadata key starting with `_` is reserved for every kind.

---

## Related

- ADR 0009, ADR 0010 — Pipeline viewers and the shared attribute panel
- ADR 0015 — Entity attribute update with impact plan
- ADR 0030 — Entity update pages (the page the drawer hosts)
