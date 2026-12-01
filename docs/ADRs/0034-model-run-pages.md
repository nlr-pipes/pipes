# ADR 0034 — Model Run Pages: Readable Detail, Update Page and Pipeline Node

**Date:** 2026-12-01
**Updated:** 2026-12-01
**Status:** Accepted

---

## Context

A model run is an entity of kind `model_run` (ADR 0007). Config intake creates it under a model
(`model -[performs]-> model_run`) and the datasets it produces beneath it (`model_run -[produced]-> dataset`).
`downstream(project)` reaches a model run through the project's project runs and models. A model run has no
relationship of its own to a project run: the model that performs it is the only parent edge.

`ModelRunSchema` (`pipes/family/contrib/default/schemas/model_run.py`) has `name`, `description`, `version` (required),
`assumptions` (list of strings), `notes`, `source_code` (an optional `SourceCode` group with `location`, `branch`, `tag`
and `image`), `config` (dict) and `env_deps` (dict). The schema has no `datasets` field: the datasets of a run are its
`produced` relationships. `ModelRunValidator` (`pipes/family/contrib/default/validators/ModelRunValidator.py`) validates
the schema only. `ModelRunUpdatePolicy` is registered for `model_run` in `KIND_POLICY_MAP` and adds no rule beyond the
base policy; the model run's rows come from the field rules of ADR 0038. The IFAC family inherits Default's schema, validator and policy.

The model run detail page (`project_model_run_detail`, `ProjectModelRunDetailView`) shows the run's metadata, lists its
datasets and confirms Delete in a centered Bootstrap modal. The delete view (`project_model_run_delete`) cascades through
`downstream(run)` and requires Admin (level 5). Entity update (ADR 0030) is enabled per kind by an entry in
`VALIDATOR_MAP` in `pipes/domain/helpers/entity_update.py`; the map holds `project`, `project_run`, `team`, `model`,
`model_run`, `dataset` and `task`, and a kind outside it is edited in the pipeline panel with the raw metadata editor of
ADR 0031 §2.

---

## Decision

Model runs are shown readably, edited through the shared update flow and shown with the structured view and edit drawer
in the pipeline. The shared mechanisms are those of ADR 0033 and are not restated here: short update routes keyed on the
entity (ADR 0033 §2), the read-only display component (ADR 0033 §3), the post-apply hook map (ADR 0033 §4; a model run
registers no hook) and the absence of a create form (ADR 0033 §8).

### 1. Model run pages and routes

| URL name | Route | View | Method | Minimum role |
|---|---|---|---|---|
| `project_model_run_detail` | `project/<int:project_pk>/models/<int:model_pk>/runs/<int:run_pk>/` | `ProjectModelRunDetailView` | GET | Viewer (1) |
| `project_model_run_update` | `project/<int:project_pk>/model-runs/<int:model_run_pk>/update/` | `ProjectModelRunUpdateView` | GET, POST | Editor (3) |
| `project_model_run_delete` | `project/<int:project_pk>/models/<int:model_pk>/runs/<int:run_pk>/delete/` | `ProjectModelRunDeleteView` | POST | Admin (5) |

### 2. Update page

`ProjectModelRunUpdateView(EntityUpdateBaseView)` sets `kind = 'model_run'`, `template_name = 'entity-update.html'` and
`embed_template_name = 'entity-update-embed.html'`, in its own file under `pipes/project/views/`. It resolves the model
run as `downstream(project).filter(kind='model_run')`, so a model run of another project, or an entity of another kind, is
a 404; the 404 comes before the permission check. Access is `user_can_update(user, model_run, 3)` (ADR 0030 §2): a
superuser, or a user with Editor on the model run or on any project that owns it. Viewer and Contributor receive
`PermissionDenied`.

The update route is keyed by the project and the model run alone (ADR 0033 §2), because a pipeline node knows only its own
pk. The detail route carries the owning model, so the success and cancel URL needs that pk: the view computes it from the
`performs` edge, the source of an incoming `performs` relationship of the run that is a `model` in
`downstream(project)`, taking the lowest pk if several qualify. Intake creates one `performs` edge per run, so there is one
candidate in practice. Apply and Cancel return to `project_model_run_detail` with `(project_pk, model_pk, run_pk)`. A model
run with no `performs` edge in the project is a 404, because the detail page it would return to could not resolve it.

The breadcrumbs run MyProject, Projects, the project, Models, the owning model, the model run, then Update. The left
sidebar is the project's (`get_sidebar_entity` returns the project) and its Models item is active on
`project_model_run_update` and `project_model_run_detail`. Kind labels come from the family.

`VALIDATOR_MAP` has the entry `'model_run': ModelRunValidator`. The form builder renders `ModelRunSchema` with the
widgets of ADR 0030 §3: `name`, `version` and `notes` as text inputs, `description` as a text area, `assumptions` as a
`list` widget, `source_code` as a `group` widget with one text input per `SourceCode` field, and `config` and `env_deps`
as `dict` widgets whose values may be nested. `source_code` is optional: a model run stored with no `source_code`, and an
update that leaves the group empty, keep the key absent. `name` must not be blank (ADR 0033 §10) and `version` must be present: the schema
does not require `version` to be non-empty, so the validator accepts a blank one and refuses a document that omits the
key. Text in `config` or `env_deps` that is not a JSON object re-renders the form with the error. The edit, review
and apply flow, the impact review (ADR 0038), the stale-form protection and the
embed mode are those of ADR 0030 §4 and ADR 0031 §4. The update page validates
model run edits with `ModelRunValidator`, and `GET /api/entity/<pk>/fields/` serves the model run's field tree. A rename updates the entity name and leaves every relationship, including `produced` edges to datasets,
in place, because relationships are keyed by entity, not by name.

### 3. Detail page and Actions menu

`ProjectModelRunDetailView` passes `is_contributor`, `is_editor` (Editor on the project, superuser bypass) and
`is_admin`. `project-model-run-detail.html` shows the run's metadata through the display component (ADR 0033 §3), so every
`ModelRunSchema` field appears: the Overview holds name, description, version and notes, with sections for the
assumptions list, the `source_code` group and the `config` and `env_deps` dictionaries, whose nested values are shown
recursively and never truncated. The page keeps the datasets table (the `produced` relationships, each linking to
`project_dataset_detail` while a project run is resolvable), the "Add Dataset > From Config" menu for Contributors and
above, the breadcrumbs and the project sidebar.

The Actions dropdown is shown to Editors and above. It holds **Edit <model run label>**, linking to
`project_model_run_update`, and, to Admins, a Danger Zone **Delete <model run label>** that opens the existing centered
Bootstrap modal and POSTs to `project_model_run_delete`. Viewers and Contributors see no Actions menu.

**Stage** (ADR 0037): the detail page title carries the model run's stage badge. A model run is In Progress until it is
marked Complete (it records a run that happened, so it is never Planning), and the update form carries the "Mark as
Complete" checkbox. While it is Complete every field except `description` and `notes` is locked.
`version`, `config` and `env_deps` are fixed at every stage: the update form shows them read only
(`LOCKED_FORM_FIELDS` in `entity_form.py`), and a posted change to one gives a `conflict` row that names cloning the
model run. `ModelRunUpdatePolicy` has no rule; the field types and rows are those of ADR 0038 (§2, §4, §6).

### 4. Delete

`ProjectModelRunDeleteView` requires Admin, resolves the run through the `performs` edges of a model in
`downstream(project)`, removes the run, its downstream entities (its datasets and their tasks) and their relationships in
one transaction, and redirects to the model's detail page. The route, view, modal and cascade stay as they are.

### 5. No create form

There is no "New model run" page. Model runs arrive through config intake ("From Config" on the model page) because a
model run is created beneath a model, which lives beneath a project run and a project, and its datasets come from the same
document (ADR 0033 §8). Creating a model run in the UI is out of scope.

### 6. Pipeline model run node

`FIELDS_KINDS` in `reactflow/src/common/AttributePanel.jsx` holds every kind that has an update page (`project`,
`project_run`, `team`, `model`, `model_run`, `dataset` and `task`), and every page that mounts a pipeline viewer passes
`updateUrls.model_run`, built from the `project_model_run_update` URL with the `__pk__` placeholder for the model run's
entity pk (ADR 0031 §5): `project-pipeline.html` and `project-run-detail.html`. The panel shows the structured view of a
model run, and its Edit button opens `project_model_run_update` in the drawer for a user whose descriptor reports
`can_edit`. After Apply the canvas, the panel and the node label refresh from the posted metadata (ADR 0031 §3). The
descriptor API, drawer, embed pages and `_`-key rules are those of ADR 0031. The route needs the project pk and the model
run pk only. The project pipeline renders model run nodes; the run pipeline renders model nodes only, so
`updateUrls.model_run` is passed there with the same value but has no node to serve. The bundles under `static/bundles/`
are committed production builds.

### 7. Persistence

No migration. Model run metadata stays JSON on the current `EntityVersion`, and an update writes no relationship.

---

## Alternatives Considered

- **A nested update URL, like the detail route.** The pipeline node knows only its own pk, so every node would need the
  owning model and project run in the URL. Rejected: the route is keyed by the project and the model run, and the view
  derives the owning model from the `performs` edge for its redirect.
- **A model run create form.** A model run is created under a model, with its datasets derived from the intake document,
  so the form would need a model picker and would duplicate intake. Rejected: creation stays in config intake.
- **A hook or special rule for the model run.** A run's metadata names no other entity, so no relationship has to follow an
  edit. Rejected: the kind registers nothing in `POST_APPLY_HOOKS`.
- **Editing the datasets of a run on its update page.** The schema has no `datasets` field, and datasets are entities with
  their own kind, validator and relationships. Rejected: the run's datasets stay a read-only table on the detail page and
  are changed through intake or the dataset pages.

---

## Consequences

- A model run detail page shows every `ModelRunSchema` field, including assumptions, `source_code`, `config` and
  `env_deps`, and keeps its dataset table, delete and breadcrumb content.
- An Editor edits a model run from the Actions menu or from the pipeline drawer with the same widgets, validation and
  impact review, and a Viewer or Contributor can do neither.
- A model run edit never changes a relationship, so a dataset link survives a rename of the run.
- A model run with no `performs` edge in the project cannot be edited from the update page or opened from its detail page.
- Model runs cannot be created in the UI.
- A model run under IFAC uses the same schema, validator, policy and pages.

---

## Related

- ADR 0003 — User authorization (Editor to edit, Admin to delete)
- ADR 0007 — Default family kinds and hierarchy (the `model_run` kind and its `performs` and `produced` relationships)
- ADR 0030 — Entity update (the form flow, shared module, validator map and policies model run joins)
- ADR 0038 — Update policies (the field types, stage rules and impact severities of the model run)
- ADR 0031 — Pipeline node panel: structured view and embedded update drawer (served kinds, drawer, embed mode)
- ADR 0033 — Model pages (the series-wide short routes, display component, post-apply hooks and no-create-form rule)
