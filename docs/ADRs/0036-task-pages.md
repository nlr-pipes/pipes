# ADR 0036 — Task Pages: Readable Detail, Update Page, Enum Select Widget and Pipeline Node

**Date:** 2026-12-01
**Updated:** 2026-12-01
**Status:** Accepted

---

## Context

A task is an entity of kind `task` (ADR 0007). Config intake creates it under a dataset (`dataset -[used]-> task`); a task
is a leaf and has no downstream entities. A dataset hangs off a model run (`model_run -[produced]-> dataset`), a model run
off a model (`model -[performs]-> model_run`) and a model off a project run (`project_run -[requires]-> model`).
`downstream(project)` reaches a task through that chain.

`TaskSchema` (`pipes/family/contrib/default/schemas/task.py`) has these fields:

- Text: `name` and `label` (required), `description`, `logs` and `notes` (default empty).
- `status`: an `ExecutionStatus` enum (`str`-valued: `PENDING`, `RUNNING`, `SUCCESS`, `FAILURE`), default `PENDING`.
- Groups: `assignee` (an optional `Person` with `email`, `first_name`, `last_name` and `organization`) and `source_code`
  (an optional `SourceCode` with `location`, `branch`, `tag` and `image`).
- Rows: `steps`, a list of `TaskStep` (`name` required, `description`).
- Optional datetimes: `scheduled_start`, `scheduled_end` and `completion_date`.
- Lists of strings: `input_datasets` and `output_datasets`, which hold dataset names as text; they are not relationships.
- Dicts: `input_parameters` and `output_values`.

`TaskValidator` (`pipes/family/contrib/default/validators/TaskValidator.py`) validates the schema only. `TaskUpdatePolicy`
is registered for `task` in `KIND_POLICY_MAP` and warns for a dataset name newly listed that the task's model run does not
produce; the task's own rows come from the field rules of ADR 0038. The IFAC family inherits Default's
schema, validator and policy.

The task detail page (`project_task_detail`, `ProjectTaskDetailView`) resolves the task as
`downstream(project).filter(kind='task')`, shows its metadata and a Context table (dataset, model run, model and project
run, found by walking the `used`, `produced`, `performs` and `requires` edges upward), and confirms Delete in a centered
Bootstrap modal. The delete view (`project_task_delete`, `ProjectTaskDeleteView`) removes the task and its relationships
and requires Editor (level 3) on the project: a task is a leaf, so the delete rule is one level below the Admin (level 5)
that the other kinds require. Entity update (ADR 0030) is enabled per kind by an entry in `VALIDATOR_MAP` in
`pipes/domain/helpers/entity_update.py`; the map holds `project`, `project_run`, `team`, `model`, `model_run`, `dataset`
and `task`, and a kind outside it is edited in the pipeline panel with the raw metadata editor of ADR 0031 §2.

An `Enum` annotation is a `str` subclass, so a classifier that tests for `str` first would give the status a free `text`
input, which would let a user type any status; the form builder (`pipes/domain/helpers/entity_form.py`) therefore tests
for an enum first (§3).

---

## Decision

Tasks are shown readably, edited through the shared update flow, with a `select` widget for the status, and shown with
the structured view and edit drawer in the pipeline. The shared mechanisms are those of ADR 0033 and are not restated
here: short update routes keyed on the entity (ADR 0033 §2), the read-only display component (ADR 0033 §3), the
post-apply hook map (ADR 0033 §4; a task registers no hook) and the absence of a create form (ADR 0033 §8).

### 1. Task pages and routes

| URL name | Route | View | Method | Minimum role |
|---|---|---|---|---|
| `project_task_list` | `project/<int:pk>/tasks/` | `ProjectTaskListView` | GET | Viewer (1) |
| `project_task_detail` | `project/<int:project_pk>/tasks/<int:task_pk>/` | `ProjectTaskDetailView` | GET | Viewer (1) |
| `project_task_update` | `project/<int:project_pk>/tasks/<int:task_pk>/update/` | `ProjectTaskUpdateView` | GET, POST | Editor (3) |
| `project_task_delete` | `project/<int:project_pk>/tasks/<int:task_pk>/delete/` | `ProjectTaskDeleteView` | POST | Editor (3) |

### 2. Update page

`ProjectTaskUpdateView(EntityUpdateBaseView)` sets `kind = 'task'`, `template_name = 'entity-update.html'` and
`embed_template_name = 'entity-update-embed.html'`, in its own file under `pipes/project/views/`. It resolves the task as
`downstream(project).filter(kind='task')`, so a task of another project, or an entity of another kind, is a 404; the 404
comes before the permission check. Access is `user_can_update(user, task, 3)` (ADR 0030 §2): a superuser, or a user with
Editor on the task or on any project that owns it. Viewer and Contributor receive `PermissionDenied`.

The detail route is keyed by the project and the task, the same pair as the update route (ADR 0033 §2), so the success and
cancel URL needs no ancestry: Apply and Cancel return to `project_task_detail` with `(project_pk, task_pk)`.

The breadcrumbs run MyProject, Projects, the project, Tasks, the task, then Update. The left sidebar is the project's
(`get_sidebar_entity` returns the project) and its Tasks item is active on `project_task_update` and `project_task_detail`.
Kind labels come from the family.

`VALIDATOR_MAP` has the entry `'task': TaskValidator`. The form builder renders `TaskSchema` with the widgets of
ADR 0030 §3 and the `select` widget of §3:

- `name`, `label`, `logs` and `notes` as text inputs, and `description` as a text area.
- `status` as a `select` (§3).
- `assignee` and `source_code` as `group` widgets with one input per sub-field.
- `steps` as a `rows` widget with one row per `TaskStep` (`name`, `description`) and a blank template row.
- `scheduled_start`, `scheduled_end` and `completion_date` as `date` widgets: a stored midnight timestamp shows as the
  bare date and any other timestamp shows in full, and a value left as shown is stored unchanged.
- `input_datasets` and `output_datasets` as `list` widgets of strings, `input_parameters` and `output_values` as `dict`
  widgets whose values may be nested; text that is not a JSON object re-renders the form with the error.

The `name` and `label` keys must be present, and `status` must be one of the four values, so an update whose metadata
lacks either key or posts another status is refused with the schema's message. `label` is a plain `str`, so an empty label
is accepted, while a blank `name` is refused by the name rule of ADR 0033 §10 (`TaskSchema.name` has no minimum length).
The schema's required keys and that rule are the only rules: `TaskValidator` adds none and the name is not checked for
uniqueness. The edit, review and apply flow, the impact review (ADR 0038), the
stale-form protection and the embed mode are those of ADR 0030 §4 and ADR 0031 §4.
The update page validates task edits with `TaskValidator`, and `GET /api/entity/<pk>/fields/` serves the
task's field tree. A rename updates the entity name and leaves the `used`
relationship from the dataset in place, because relationships are keyed by entity, not by name. `input_datasets` and
`output_datasets` are text: editing them never creates or removes a relationship.

### 3. The `select` widget for enum fields

`entity_form.py` classifies a schema field whose annotation is an `Enum` subclass, optionally wrapped in `Optional`, whose
members are all strings, as the widget `select`. The check runs before the generic `str` check, because a string enum is a
`str` subclass. A non-string enum falls through to the generic classification, and no other widget is affected.

- **`FormField.choices`.** `FormField` has a `choices` list holding the enum's values in declaration order, empty for every
  other widget. `field_to_dict` serialises it as `choices` in the descriptor served by `GET /api/entity/<pk>/fields/`.
  The `display` of a `select` is the stored value, or empty when none is stored.
- **Rendering.** `partials/entity-form-field.html` renders a `select` as a `<select>` with one `<option>` per choice, the
  stored value selected, and a `<label>` bound to it by `for` and `id` so it has an accessible name. The select has an
  empty first option when the field is optional or when no value is stored, so an untouched submit leaves an absent or
  `null` key as it was. A required field with a stored value has no empty option.
- **Reading.** The reader keeps the posted value as a string and does not coerce it to the enum: the validator is the one
  place that rejects a value outside the enum. A blank post follows the existing scalar rules (an absent key stays absent;
  a stored value becomes `null` for an optional field and `''` otherwise). A value outside the choices fails validation with
  the schema's message and the form is re-rendered with the attempted value selected, as an extra option the user can see,
  so a hand-edited request is reported and not silently replaced.
- **Display.** In the display component (ADR 0033 §3) and in the React `buildViewModel` (`reactflow/src/common/panelLogic.js`),
  `select` is a scalar widget: its value is an Overview row in schema order, not a section.

`TaskSchema.status` is the only enum field in the schema set; a later enum field in any family takes the same widget with
no further change.

### 4. Detail page and Actions menu

`ProjectTaskDetailView` keeps its lookup chain and passes `is_editor` (Editor on the project, superuser bypass), the one
flag that gates the Actions menu and the delete modal. `project-task-detail.html` shows the task's metadata through the
display component (ADR 0033 §3), so every `TaskSchema` field appears: the Overview holds the scalar fields (name, label, status, description, the three
dates, logs and notes), with sections for the `assignee` and `source_code` groups, the `steps` table and the
`input_datasets`, `output_datasets`, `input_parameters` and `output_values` fields, whose nested values are shown
recursively and never truncated. The header keeps the coloured status badge. The page keeps the Context table (dataset,
model run, model and project run, each linking to its detail page), the breadcrumbs and the project sidebar.

The Actions dropdown is shown to Editors and above. It holds **Edit <task label>**, linking to `project_task_update`, and a
Danger Zone **Delete <task label>** that opens the existing centered Bootstrap modal and POSTs to `project_task_delete`;
both items follow the Editor rule of the existing delete. Viewers and Contributors see no Actions menu.

**Stage** (ADR 0037): the detail page title carries the task's stage badge, and the task list has a Stage column. A task
has no stored mark and no "Mark as Complete" checkbox: its stage follows `status` (`PENDING` Planning, `RUNNING` and
`FAILURE` In Progress, `SUCCESS` Complete). While the task is Complete the Key Non-structural and Structural fields are locked, except `status`
(the Non-structural `name`, `description`, `label`, `notes` and `logs` stay editable), and reopening it means changing
`status` away from `SUCCESS`, which gives a `warning` that lists the model run and dataset; that change and edits to the
other fields are two applies. The update page of a Complete task carries a static note saying so and no Stage
fieldset. `completion_date` has no range rule (`info` until Complete, then `conflict`) and the task dates follow the date
rule. While the task is In Progress, a dataset name newly listed in `input_datasets` or `output_datasets` that its model
run does not produce gives one warning per name (ADR 0038 §4, §5).

### 5. Delete

`ProjectTaskDeleteView` requires Editor (level 3) on the project, resolves the task through `downstream(project)`, removes
the task and its relationships in one transaction and redirects to the project's tasks list. The route, view, modal and
rule stay as they are.

### 6. No create form

There is no "New task" page. Tasks arrive through config intake ("Add Tasks > From Config" on the dataset page), because a
task is created beneath a dataset, which lives beneath a model run, a model, a project run and a project (ADR 0033 §8).
Creating a task in the UI is out of scope.

### 7. Pipeline task node

`FIELDS_KINDS` in `reactflow/src/common/AttributePanel.jsx` is
`['project', 'project_run', 'team', 'model', 'model_run', 'dataset', 'task']`, and `updateUrls.task` is built from the
`project_task_update` URL with the `__pk__` placeholder for the task's entity pk (ADR 0031 §5). Only the project pipeline
renders task nodes, so `project-pipeline.html` passes `updateUrls.task`; the run pipeline renders model nodes only, so
`project-run-detail.html` passes no `task` entry. The panel shows the structured view of a task, with the status as an
Overview row, and its Edit button opens `project_task_update` in the drawer for a user whose descriptor reports `can_edit`;
the drawer hosts the same `select`. After Apply the canvas, the panel and the node label refresh from the posted metadata
(ADR 0031 §3). The descriptor API, drawer, embed pages and `_`-key rules are those of ADR 0031. The route needs the project
pk and the task pk only. The bundles under `static/bundles/` are committed production builds.

### 8. Example task

A development database can hold one example task so the pages can be seen with real content. It is created by hand in the
local development database, not by a migration, fixture or committed script: an idempotent-by-name `Entity(kind='task')`
with a current `EntityVersion` whose metadata is valid for `TaskSchema` (a label such as `QAQC`, the status `PENDING`, two
steps, dates, an assignee, a source code group, input and output dataset names and parameters, modelled on
`example-data/tasks/*`) and a `dataset -[used]-> task` relationship, under an existing dataset of the development
database. Its page URL, `/project/<project_pk>/tasks/<task_pk>/`, is reported when it is created. No test reads this row:
tests build their own tasks.

### 9. Persistence

No migration. Task metadata stays JSON on the current `EntityVersion`, and an update writes no relationship.

---

## Alternatives Considered

- **Keep `status` a free-text input.** Needs no new widget, but accepts any text and relies on the validator to refuse a
  typo after the round trip. Rejected: the form offers exactly the four values and the validator still refuses any other.
- **A task-only status control.** Hard-codes one field of one kind in the template. Rejected: the widget is chosen from the
  schema's annotation, so any enum field gets it.
- **Coerce the posted value to the enum in the reader.** Would raise on a bad value before validation and bypass the one
  place that reports errors. Rejected: the reader keeps the string and the validator rejects it.
- **A task create form.** A task is created under a dataset, with its dataset names and parameters derived from the intake
  document, so the form would need a dataset picker and would duplicate intake. Rejected: creation stays in config intake.
- **Tie `input_datasets` and `output_datasets` to relationships.** The fields hold names as text and an output dataset may
  not exist as an entity. Rejected: the `used` edge is the only dataset link and the edit never changes it.
- **A committed example task or fixture.** Adds data to the repository that tests could come to depend on. Rejected: the
  example lives in the local development database only.

---

## Consequences

- A task detail page shows every `TaskSchema` field, including the assignee, source code, steps, dataset names and the two
  dictionaries, and keeps its Context, delete and breadcrumb content.
- An Editor edits a task from the Actions menu or from the pipeline drawer with the same widgets, validation and impact
  review, and a Viewer or Contributor can do neither. Editing and deleting a task need the same role, Editor, because a
  task is a leaf.
- The status is chosen from the four values in the form, the pipeline drawer and the descriptor API; a request that posts
  another value is refused and re-rendered.
- The `select` widget and `FormField.choices` serve any later enum-typed field without a template or schema change.
- A task edit never changes a relationship, so the dataset link survives a rename, and an edited dataset name list does not
  follow any entity.
- Tasks cannot be created in the UI.
- A task under IFAC uses the same schema, validator, policy and pages.

---

## Related

- ADR 0003 — User authorization (Editor to edit and to delete a task)
- ADR 0007 — Default family kinds and hierarchy (the `task` kind and its `used` relationship)
- ADR 0030 — Entity update (the form flow, shared module, validator map and policies task joins)
- ADR 0038 — Update policies (the field types, stage rules and impact severities of the task)
- ADR 0031 — Pipeline node panel: structured view and embedded update drawer (served kinds, drawer, embed mode)
- ADR 0033 — Model pages (the series-wide short routes, display component, post-apply hooks and no-create-form rule)
- ADR 0034 — Model run pages (the model run a task's dataset belongs to)
- ADR 0035 — Dataset pages (the dataset a task is used by, and its "Add Tasks" menu)
