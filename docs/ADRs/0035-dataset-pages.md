# ADR 0035 — Dataset Pages: Readable Detail, Update Page and Pipeline Node

**Date:** 2026-12-01
**Updated:** 2026-12-01
**Status:** Accepted

---

## Context

A dataset is an entity of kind `dataset` (ADR 0007). Config intake creates it under a model run
(`model_run -[produced]-> dataset`), and the tasks that use it beneath it (`dataset -[used]-> task`). A model run hangs
off a model (`model -[performs]-> model_run`) and a model off a project run (`project_run -[requires]-> model`).
`downstream(project)` reaches a dataset through that chain.

`DatasetSchema` (`pipes/family/contrib/default/schemas/dataset.py`) has these fields:

- Text: `name`, `version` and `location` (a dict) are required; `display_name`, `previous_version`, `data_format` and
  `schema_info` are optional; `description`, `hash_value`, `comments` and `resource_url` default to empty.
- Groups: `registration_author` (a required `Person` with `email`, `first_name`, `last_name` and `organization`),
  `temporal_info` and `spatial_info` (each with `extent`, `fidelity` and an `other` dict) and `source_code` (a required
  `SourceCode` with `location`, `branch`, `tag` and `image`).
- Lists of scalars: `weather_years` and `model_years` (integers), `units`, `scenarios` (required), `sensitivities` and
  `relevant_links` (strings).
- Dicts: `location` and `other`.

The schema has no `version_status` field; it appears only in the schema's docstring. `DatasetValidator`
(`pipes/family/contrib/default/validators/DatasetValidator.py`) validates the schema only. `DatasetUpdatePolicy` is
registered for `dataset` in `KIND_POLICY_MAP` and warns the tasks of the model run that list a renamed dataset; the
dataset's own rows come from the field rules of ADR 0038. The IFAC family inherits Default's schema, validator and
policy.

The dataset detail page (`project_dataset_detail`, `ProjectDatasetDetailView`) resolves its entities by a chain of
lookups: the project run and the model in `downstream(project)`, the model run through the model's `performs`
relationships, and the dataset through the model run's `produced` relationships. It shows the dataset's metadata and
its context, lists the tasks that used the dataset, and confirms Delete in a centered Bootstrap modal. The delete view
(`project_dataset_delete`) resolves the dataset through `downstream(project)`, cascades through `downstream(dataset)` and
requires Admin (level 5). Entity update (ADR 0030) is enabled per kind by an entry in `VALIDATOR_MAP` in
`pipes/domain/helpers/entity_update.py`; the map holds `project`, `project_run`, `team`, `model`, `model_run`, `dataset`
and `task`, and a kind outside it is edited in the pipeline panel with the raw metadata editor of ADR 0031 §2.

---

## Decision

Datasets are shown readably, edited through the shared update flow and shown with the structured view and edit drawer in
the pipeline. The shared mechanisms are those of ADR 0033 and are not restated here: short update routes keyed on the
entity (ADR 0033 §2), the read-only display component (ADR 0033 §3), the post-apply hook map (ADR 0033 §4; a dataset
registers no hook) and the absence of a create form (ADR 0033 §8).

### 1. Dataset pages and routes

| URL name | Route | View | Method | Minimum role |
|---|---|---|---|---|
| `project_dataset_detail` | `project/<int:project_pk>/runs/<int:run_pk>/models/<int:model_pk>/model-runs/<int:model_run_pk>/datasets/<int:ds_pk>/` | `ProjectDatasetDetailView` | GET | Viewer (1) |
| `project_dataset_update` | `project/<int:project_pk>/datasets/<int:dataset_pk>/update/` | `ProjectDatasetUpdateView` | GET, POST | Editor (3) |
| `project_dataset_delete` | `project/<int:project_pk>/runs/<int:run_pk>/models/<int:model_pk>/model-runs/<int:model_run_pk>/datasets/<int:ds_pk>/delete/` | `ProjectDatasetDeleteView` | POST | Admin (5) |

### 2. Update page

`ProjectDatasetUpdateView(EntityUpdateBaseView)` sets `kind = 'dataset'`, `template_name = 'entity-update.html'` and
`embed_template_name = 'entity-update-embed.html'`, in its own file under `pipes/project/views/`. It resolves the dataset
as `downstream(project).filter(kind='dataset')`, so a dataset of another project, or an entity of another kind, is a 404;
the 404 comes before the permission check. Access is `user_can_update(user, dataset, 3)` (ADR 0030 §2): a superuser, or a
user with Editor on the dataset or on any project that owns it. Viewer and Contributor receive `PermissionDenied`.

The update route is keyed by the project and the dataset alone (ADR 0033 §2), because a pipeline node knows only its own
pk. The detail route carries the project run, the model and the model run, so the success and cancel URL needs those three
pks, and the view computes them from the dataset's ancestry. Every link is resolved inside the URL project:

1. The owning model run is the source of a `produced` relationship into the dataset whose kind is `model_run` and which
   is in `downstream(project)`, taking the lowest pk among those whose chain (steps 2 and 3) resolves. A producer outside
   the project, or one with no model or project run in the project, never hides a producer that resolves.
2. Its model is the source of a `performs` relationship into that model run whose kind is `model` and which is in
   `downstream(project)`, taking the lowest pk among those for which step 3 resolves.
3. The project run is the project run in `downstream(project)` with the lowest pk whose `requires` relationship targets
   that model. A model required by several project runs of the project therefore resolves to the first of them.

Intake creates one `produced` edge and one `performs` edge per entity, so steps 1 and 2 have one candidate in practice;
step 3 is the one that can be ambiguous, and the lowest-pk rule makes the redirect deterministic. A dataset for which no
chain resolves in the project is a 404, because the detail page it would return to could not resolve it. Apply and Cancel return to
`project_dataset_detail` with `(project_pk, run_pk, model_pk, model_run_pk, ds_pk)`.

The breadcrumbs run MyProject, Projects, the project, Datasets, the dataset, then Update. The left sidebar is the project's
(`get_sidebar_entity` returns the project) and its Datasets item is active on `project_dataset_update` and
`project_dataset_detail`. Kind labels come from the family.

`VALIDATOR_MAP` has the entry `'dataset': DatasetValidator`. The form builder renders `DatasetSchema` with the widgets of
ADR 0030 §3:

- `name`, `display_name`, `version`, `hash_value`, `previous_version`, `data_format`, `schema_info`, `comments` and
  `resource_url` as text inputs, and `description` as a text area.
- `registration_author`, `temporal_info`, `spatial_info` and `source_code` as `group` widgets with one input per
  sub-field; the `other` dict inside `temporal_info` and `spatial_info` is a `dict` widget.
- `weather_years` and `model_years` as `list` widgets whose lines are read as integers, and `units`, `scenarios`,
  `sensitivities` and `relevant_links` as `list` widgets of strings; a line that is not an integer in `weather_years` or
  `model_years` is refused by validation and re-renders the form.
- `location` and `other` as `dict` widgets whose values may be nested; text that is not a JSON object re-renders the form
  with the error.

`registration_author` requires an `email`, `scenarios` and `source_code` must be present and `location` must be an object,
so an update that removes one of them is refused with the schema's message. `DatasetSchema.name` has no minimum
length, so the name rule of ADR 0033 §10 is what refuses a blank name (and keeps `Entity.name` equal to the metadata
name); a blank `version` is accepted. The schema's required keys and that rule are the only rules: `DatasetValidator`
adds none. The edit, review and apply flow, the impact review (ADR 0038), the stale-form protection and the embed mode are those of ADR 0030 §4 and ADR 0031 §4.
The update page validates dataset edits with `DatasetValidator`, and `GET /api/entity/<pk>/fields/` serves the
dataset's field tree. A rename updates the entity name and leaves every
relationship, including the `produced` edge from the model run and the `used` edges to tasks, in place, because
relationships are keyed by entity, not by name.

### 3. Detail page and Actions menu

`ProjectDatasetDetailView` keeps its lookup chain and passes `is_contributor`, `is_editor` (Editor on the project,
superuser bypass) and `is_admin`. `project-dataset-detail.html` shows the dataset's metadata through the display
component (ADR 0033 §3), so every `DatasetSchema` field appears: the Overview holds the scalar fields (name, display name,
version, hash value, previous version, data format, schema info, description, comments and resource URL), with sections
for the `registration_author`, `temporal_info`, `spatial_info` and `source_code` groups, the `weather_years`,
`model_years`, `units`, `scenarios`, `sensitivities` and `relevant_links` lists, and the `location` and `other`
dictionaries, whose nested values are shown recursively and never truncated. The page keeps the Context table (project
run, model and model run), the tasks table (the `used` relationships, each linking to `project_task_detail`), the
"Add Tasks > From Config" menu for Contributors and above, the breadcrumbs and the project sidebar.

The Actions dropdown is shown to Editors and above. It holds **Edit <dataset label>**, linking to
`project_dataset_update`, and, to Admins, a Danger Zone **Delete <dataset label>** that opens the existing centered
Bootstrap modal and POSTs to `project_dataset_delete`. Viewers and Contributors see no Actions menu.

**Stage** (ADR 0037): the detail page title carries the dataset's stage badge, and the dataset list has a Stage column. A
dataset is In Progress until it is marked Complete (it records produced data, so it is never Planning), and the update
form carries the "Mark as Complete" checkbox. While it is Complete the Key Non-structural and Structural fields are locked, except `name` (the
Non-structural fields such as `description`, `display_name` and `location` stay editable). `hash_value` is the signal
that the data changed: it gives a `warning` while no task under the dataset has started and a `conflict` once a task is
In Progress or Complete or the dataset is Complete, compared exactly (a whitespace-only edit is a change), and its message
names creating a new dataset version (ADR 0038 §4). While it is In Progress, renaming it warns each task of the same model
run that lists the old name in `input_datasets` or `output_datasets`.

### 4. Delete

`ProjectDatasetDeleteView` requires Admin, resolves the dataset through `downstream(project)`, removes the dataset, its
downstream entities (its tasks) and their relationships in one transaction, and redirects to the project's datasets list.
The route, view, modal and cascade stay as they are.

### 5. No create form

There is no "New dataset" page. Datasets arrive through config intake because a dataset is created beneath a model run,
which lives beneath a model, a project run and a project, and its tasks come from the same document (ADR 0033 §8).
Creating a dataset in the UI is out of scope.

### 6. Pipeline dataset node

`FIELDS_KINDS` in `reactflow/src/common/AttributePanel.jsx` holds every kind that has an update page (`project`,
`project_run`, `team`, `model`, `model_run`, `dataset` and `task`), and the page that mounts the project pipeline,
`project-pipeline.html`, passes `updateUrls.dataset`, built from the `project_dataset_update` URL with the `__pk__`
placeholder for the dataset's entity pk (ADR 0031 §5). The project pipeline renders dataset nodes; the run pipeline
renders model nodes only, so `project-run-detail.html` passes no `dataset` entry. The panel shows the structured view of
a dataset, and its Edit button opens `project_dataset_update` in the drawer for a user whose descriptor reports
`can_edit`. After Apply the canvas, the panel and the node label refresh from the posted metadata (ADR 0031 §3). The
descriptor API, drawer, embed pages and `_`-key rules are those of ADR 0031. The route needs the project pk and the
dataset pk only. The bundles under `static/bundles/` are committed production builds.

### 7. Persistence

No migration. Dataset metadata stays JSON on the current `EntityVersion`, and an update writes no relationship.

---

## Alternatives Considered

- **A nested update URL, like the detail route.** The pipeline node knows only its own pk, so every dataset node would
  need the project run, model and model run in the URL. Rejected: the route is keyed by the project and the dataset, and
  the view derives the three ancestors from the `produced`, `performs` and `requires` edges for its redirect.
- **A dataset create form.** A dataset is created under a model run, with its tasks derived from the intake document, so
  the form would need a model run picker and would duplicate intake. Rejected: creation stays in config intake.
- **A hook or special rule for the dataset.** A dataset's metadata names no other entity, so no relationship has to
  follow an edit. Rejected: the kind registers nothing in `POST_APPLY_HOOKS`.
- **Editing the tasks of a dataset on its update page.** The schema has no tasks field, and tasks are entities with their
  own kind, validator and relationships. Rejected: the tasks stay a read-only table on the detail page and are changed
  through intake or the task pages.

---

## Consequences

- A dataset detail page shows every `DatasetSchema` field, including the author, temporal and spatial groups, the source
  code, the year, unit, scenario and link lists and the `location` and `other` dictionaries, and keeps its context,
  task, delete and breadcrumb content.
- An Editor edits a dataset from the Actions menu or from the pipeline drawer with the same widgets, validation and impact
  review, and a Viewer or Contributor can do neither.
- A dataset edit never changes a relationship, so the model run link and the task links survive a rename.
- A dataset whose ancestry in the project is incomplete cannot be edited from the update page or opened from its detail
  page.
- A dataset reachable through a model that several project runs require returns to the detail page under the lowest-pk
  project run; the dataset itself is the same entity under every run.
- Datasets cannot be created in the UI.
- A dataset under IFAC uses the same schema, validator, policy and pages.

---

## Related

- ADR 0003 — User authorization (Editor to edit, Admin to delete)
- ADR 0007 — Default family kinds and hierarchy (the `dataset` kind and its `produced` and `used` relationships)
- ADR 0030 — Entity update (the form flow, shared module, validator map and policies dataset joins)
- ADR 0038 — Update policies (the field types, stage rules and impact severities of the dataset)
- ADR 0031 — Pipeline node panel: structured view and embedded update drawer (served kinds, drawer, embed mode)
- ADR 0033 — Model pages (the series-wide short routes, display component, post-apply hooks and no-create-form rule)
- ADR 0034 — Model run pages (the model run a dataset belongs to, and the ancestry rule it shares)
