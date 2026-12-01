# ADR 0030 — Entity Update for Project, Project Run, Model, Model Run, Dataset and Task

**Date:** 2026-11-30
**Updated:** 2026-11-30, 2026-12-01
**Status:** Accepted

---

## Context

An entity's metadata (`EntityVersion.metadata`) can be changed after intake, and a change can invalidate related
entities: shrinking a project's `scheduled_end` can leave project runs and model runs outside the project's dates.
ADR 0015 introduced an impact analysis for this: before a change is written, the full upstream and downstream graph
is walked, and only entities with something to report (`info`, `warning` or `conflict`) are listed. Update policies exist for seven kinds:
`project`, `project_run`, `model`, `model_run`, `dataset`, `task` and `team`
(`pipes/family/contrib/<family>/policies/`, `KIND_POLICY_MAP`).

One editor uses that analysis: the server-rendered entity form (§4). It is reached from the Actions menu of the detail
page of an enabled kind (§1); a user also reaches it from the pipeline viewer by selecting a node, which opens the same
page in a drawer (ADR 0031).

A schema-only validation path, which locates the schema by importing `pipes.family.contrib.<family>.schemas.<kind>` and
name-matching a class, is the rationale for a shared module (§2):

- **Validation would be inconsistent.** Under the IFAC family the `project` schema lives in `usecase.py`, so the import
  fails and a schema-only path skips validation silently. The per-kind validator map of §2 validates the same way in
  every family.
- **Rules written inline are copied.** Schema lookup, validation, impact planning, the version save and the
  `Entity.name` sync belong in one module; written inline in each view, they would drift.

Catalog already has a server-rendered, schema-driven edit page that derives its fields from a Pydantic schema and
re-validates on save (ADR 0016, ADR 0029). Entity edits need the same shape of page, but the project and catalog
apps are kept separable: project code does not import catalog code.

---

## Decision

### 1. Scope and rollout: six kinds, one at a time

The update capability covers `project`, `project_run`, `model`, `model_run`, `dataset` and `task`. It is built once
as kind-agnostic infrastructure and switched on per kind, one kind per step, in this order:

1. `project`
2. `project_run`
3. `model`
4. `model_run`
5. `dataset`
6. `task`

`team` is enabled through the same infrastructure under ADR 0032 and is not one of the six rollout steps. Each step is
complete on its own (code, tests, docs) before the next starts. A step adds, for its kind: one entry in
the validator map (§2), one concrete view and URL (§4), an Update item in the Actions menu of that kind's detail page
(§5), and tests.

Enabled kinds: `project`, `project_run`, `team`, `model`, `model_run`, `dataset`, `task`. The team update page, its name rule
and its create and delete pages are in ADR 0032; the model update page and its team-link rule are in ADR 0033; the model
run update page is in ADR 0034; the dataset update page and its ancestry-derived redirect are in ADR 0035; the task update
page and the `select` widget for enum fields are in ADR 0036.

The catalog kinds (`catalog_model`, `catalog_dataset`) are not part of this ADR. Catalog kinds have their own edit
surfaces (ADR 0029).

### 2. One shared module owns the update rules

`pipes/domain/helpers/entity_update.py` is the only place that validates, plans and applies an entity metadata
change. It lives in the domain app because it is built on `Entity` and `ImpactAnalyzer`. Every function takes an `Entity` and the full proposed `metadata` dict:

| Function | Responsibility |
|---|---|
| `resolve_validator(entity)` | Returns the per-kind validator from a `{kind: validator}` map inside the module (`ProjectValidator`, `ProjectRunValidator`, `ModelValidator`, `ModelRunValidator`, `DatasetValidator`, `TaskValidator`). A kind with no entry keeps the schema-only check: import the family's schema module for the kind, name-match the class, skip when absent. `project`, `project_run`, `team` (`TeamValidator`), `model` (`ModelValidator`), `model_run` (`ModelRunValidator`), `dataset` (`DatasetValidator`) and `task` (`TaskValidator`) have entries. |
| `validate_metadata(entity, proposed)` | Returns a list of error strings; empty when valid. Runs the kind's validator, the `Entity.name` length check, the blank-name rule (a whitespace-only string `name` is refused for every kind except `team`, whose own rule reports it; ADR 0033 §10) and, when the kind has an entry in `EXTRA_VALIDATORS`, that function. |
| `normalise_metadata(kind, metadata)` | Applies the kind's entry in `NORMALISERS` (identity for a kind without one); `apply_update` calls it before validating and storing. |
| `validate_new_metadata(kind, parent, proposed)` | The create-flow counterpart of `validate_metadata` (ADR 0032 §5): returns `(normalised, errors)` for a new `kind` entity under `parent`, using `VALIDATOR_MAP`, `NORMALISERS`, the same blank-name rule (team exempt) and `EXTRA_VALIDATORS`; raises `ValueError` for a kind without a validator. |
| `user_can_update(user, entity, min_level=3)` | The access gate of the entity form and of `EntityFieldsAPI`: true for a superuser, or for a user holding `min_level` on the entity or on any project that owns it (`owning_projects`, the project ancestors from `upstream`). Collaborators are bound to the project, not to each run, so a project role counts; an entity reachable from several projects is editable by a collaborator of any one of them. |
| `plan_changes(entity, changes, proposed=None, stage=..., ctx=None)` | Plans a partial change dict: runs `ImpactAnalyzer` with the entity's stage (ADR 0037 §4, derived unless `stage` is given), then appends the rows of the field-rules engine (`evaluate`, ADR 0038), which read the whole `proposed` metadata (default: the stored metadata with `changes` laid over it). A `conflict` row from the engine makes the plan unappliable (`can_apply` false). It takes a patch, so an omitted key means unchanged and a value equal to the stored one is not a change. |
| `plan_update(entity, proposed, complete=None, stage=..., ctx=None)` | Derives the entity's stage once (unless `stage` is given), computes the changed keys against the current version and calls `plan_changes` with the full proposal, so a stored key the proposal omits counts as a change. `complete` (`True` mark, `False` reopen, `None` leave) adds a `Stage` row to the change summary and, when marking Complete, a `warning` row per descendant still In Progress (ADR 0037 §3). Returns the `ImpactPlan`. |
| `apply_update(entity, proposed, user=None, *, complete=None, confirm_warnings=False)` | Re-runs `plan_update` as a server-side guard and refuses with reason `conflict` when `can_apply` is false, then validates (reason `invalid`), then refuses with reason `unconfirmed` when the plan has a warning (`needs_confirm`) and `confirm_warnings` is false; in each refusal nothing is written. Otherwise, in one transaction, it saves `EntityVersion.metadata`, sets `Entity.name` when `metadata['name']` changed, runs the post-apply hook and, when `complete` is not `None`, sets (`True`) or clears (`False`) the Complete mark (`Entity.completed_at`/`completed_by`). `complete` raises `ValueError` for a kind with no stored mark (a task). The save records `EntityVersion.updated_at` and, for an authenticated `user`, `EntityVersion.updated_by`; the update form passes `request.user`, and a refused apply writes neither. Returns an object with `ok`, `plan`, `errors` and `reason`. |
| `metadata_fingerprint(metadata)` / `form_fingerprint(entity)` | `metadata_fingerprint` is the SHA-256 of canonical JSON. `form_fingerprint` is what the update form's stale-form check compares: the plain metadata fingerprint when the entity is not marked Complete (and for every task), and a fingerprint that also includes the mark when it is marked. |

Two `{kind: function}` maps beside `VALIDATOR_MAP` hold kind-specific rules that do not fit a schema. `EXTRA_VALIDATORS`
functions have the signature `(owning projects, entity or None, proposed) -> list[str]` and run after the validator;
`team` maps to `team_name_errors` (a team name is required and unique within its project, case-insensitive after
trimming; ADR 0032 §3). `NORMALISERS` functions take and return a metadata dict; `team` maps to
`normalise_team_metadata`, which trims the name. Both team functions live in `pipes/domain/helpers/team_rules.py`.

`POST_APPLY_HOOKS` is a third `{kind: function}` map: `(entity, old_metadata, new_metadata, user) -> None`, called by
`apply_update` inside its transaction after the version is saved and `Entity.name` is synced, with both metadata dicts
stripped of `_` keys and normalised. A refused apply (conflict, validation error, no current version) runs no hook, an
exception from a hook rolls back the whole apply, and a kind without an entry runs nothing. The update page reaches it through
`apply_update`. `model` maps to `sync_model_team_link`
(`pipes/domain/helpers/model_rules.py`, ADR 0033 §5).

The per-kind validators validate one entity's own metadata (schema plus its intrinsic rules, for example
`scheduled_start < scheduled_end` for a project). Cross-entity checks such as "a run's dates fall inside its
project's dates" belong to the impact policies and are reported as impact rows (§8), so the shared module needs no
parent context to validate.

`apply_update` stores the proposed dict as given after `strip_ui_keys` and the kind's normaliser (team names are
trimmed), not the validator's normalised dump. Every surface therefore writes the same bytes, and a field the user
did not touch is never rewritten.

Adding a kind to the validator map applies that kind's validator in the update form's review and apply steps. A kind
without a map entry keeps the schema-only check.

### 3. One edit surface, two entry points

| Entry point | Where | What it shows | Edits through |
|---|---|---|---|
| Detail page | Actions → `Update <kind label>` | The kind's detail page, then the update page `.../update/` | Entity form, full page |
| Pipeline panel | Pipeline viewers, node attribute panel | A structured view of the node's fields; the Edit button opens the same entity form in a drawer (ADR 0031) | Entity form, `?embed=1` |

The entity form is a Django form built from the kind's schema and calls the shared module directly. It requires Editor
(level 3) or superuser on the entity or on any project that owns it (`user_can_update`, §2); the pipeline panel's Edit
button appears only when `EntityFieldsAPI` reports `can_edit`. For a `project_run` the pipeline panel is the run viewer's
root run node, which carries the run's pk (`runMeta._entity_pk`, set in `project-run-detail.html`) to fetch its field
descriptors and fill its update URL.

### 4. The entity form

**Views.** `EntityUpdateBaseView` (`pipes/domain/views/EntityUpdateBaseView.py`) implements the form flow once and is
domain-level: it names no project URL, template or breadcrumb. A subclass in the project app supplies `kind`,
`template_name` (required; the base raises `ImproperlyConfigured` without it), the entity lookup, breadcrumbs, the
cancel URL and the redirect after Apply. `entity-update.html` and its partials stay in `pipes/project/templates/`.
Each enabled kind has a one-class-per-file subclass (`ProjectUpdateView`, `ProjectRunUpdateView`,
`ProjectTeamUpdateView`, `ProjectModelUpdateView`, `ProjectModelRunUpdateView`, `ProjectDatasetUpdateView` and `ProjectTaskUpdateView`) that supplies the kind, how the
entity is resolved from the URL, the page title and the redirect target after Apply. Login is required; Viewer and
Contributor receive `PermissionDenied`, after the entity lookup, so an entity that does not exist (or does not belong
to the URL's project) is a 404 first. The project view is `ProjectUpdateView`, URL name `project_update`, route
`project/<int:pk>/update/`. The run view is `ProjectRunUpdateView`, URL name `project_run_update`, route
`project/<int:project_pk>/runs/<int:run_pk>/update/`: it resolves the run through `downstream(project)` exactly as
`ProjectRunDetailView` does, redirects to and cancels back to `project_run_detail`, and its breadcrumbs run MyProject,
Projects, the project, Runs, the run, Update. The base view's `get_sidebar_entity(entity)` hook (default: the entity
itself) names the entity the left sidebar is built around and reaches the template as `sidebar_entity`; the run view
returns its project, because the project sidebar's links are keyed by the project pk. Routes for the other kinds
follow the nested routes of their detail pages and are fixed in the step that adds them.

**Schema-driven fields.** `pipes/domain/helpers/entity_form.py` is kind-agnostic, is written for the project
hierarchy and imports nothing from `pipes/catalog/`:

- `build_entity_form_fields(meta, schema_class)` derives field descriptors (label, widget, current value, a dotted
  `post_name`, nested groups, repeatable rows for lists of nested models) from the kind's Pydantic schema, taken from
  `resolve_validator(entity).SCHEMA_CLASS`. A field added to a schema appears on its form with no template change.
- `read_entity_form_submission(meta, schema_class, post)` rebuilds the metadata dict from POST using the same
  `post_name`s, so rendering and reading back cannot drift. A submit that changes nothing yields metadata equal to
  the stored metadata, and therefore an empty change list. Date inputs display the first ten characters and write
  back the original stored string when unchanged.
- A string-valued `Enum` field (optionally `Optional`) is a `select` widget: a `<select>` with one option per enum value
  (`FormField.choices`, serialised as `choices`), an empty first option when the field is optional or has no stored
  value, and the posted value kept as a string so the validator is the one place that refuses a value outside the enum
  (ADR 0036 §3). A task's `status` is the one such field.
- A list of plain values (`list[str]`, `list[int]`, `list[float]`) is a `list` widget: a textarea with one item per
  line, such as a run's `assumptions` and `scenarios`. A plain `dict` field with no model is a `dict` widget: JSON in
  a textarea, such as a run's `requirements`; text that is not a JSON object is a validation error shown on the form.
  A field the builder cannot edit (a union, a list of mixed values) renders read-only and its stored value is
  preserved on submit.
- An `Any` field (`Requirement.value`) is a text input when its stored value is missing, null or a string, and a
  `json` widget when it is a list, dict, number or bool. The `json` widget shows `json.dumps(value,
  ensure_ascii=False)` and, when the posted text is unchanged, keeps the stored value exactly. Edited text is parsed
  as JSON (no `NaN`/`Infinity` constants, no non-finite numbers, a too-deeply nested value counts as unparsable): the
  parsed value is stored, and text that does not parse is stored as the raw string, which the review step shows as a
  type change. In the text input, edited text that starts with `[` or `{` and parses to a list or dict stores that
  list or dict, so `[2025, 2030]` can be typed into a new row; any other text, and a string left unchanged, stays a
  string.
- Repeatable rows (lists of nested models) are added and removed in the browser by
  `pipes/project/static/js/entity-update.js`.
- The field partial is `partials/entity-form-field.html` and the page is `entity-update.html`, both under
  `pipes/project/templates/`.

**Flow.** The view keeps no server-side draft:

1. `GET` renders the form from the current metadata.
2. `POST action=review` rebuilds the metadata, reads the Mark as Complete checkbox (`mark_complete`; project, project
   run, model, model run and dataset only), calls `validate_metadata` and `plan_update(..., complete=...)`. Validation
   errors re-render the form with the attempted values. A review whose change summary is empty stays on the edit page
   with the message "No changes to apply." Otherwise the page renders in review mode: the change summary (from → to,
   with a `Stage` row when the mark changes), the impacts (`info`, `warning` and `conflict` rows ordered conflict,
   warning, info, each with a coloured severity badge, ADR 0015 and ADR 0038 §6), **Back to edit** and **Apply**.
   **Apply** is disabled when `can_apply` is false. When the plan has a warning and no conflict (`needs_confirm`), the
   page shows the checkbox "I have reviewed these impacts" (`confirm_warnings`) and **Apply** (the page's button and the
   modal's) stays disabled until it is ticked.
3. The review page carries the reviewed metadata as a hidden `proposed_json` field and the stage choice as a hidden
   `proposed_stage` field (`complete` or `open`, present only for a kind that has the checkbox; any other value is
   refused with the "proposed changes could not be read" error), and the form fields are not rendered again. **Back to edit** (`action=edit`) re-renders the form from that `proposed_json`; a value that is
   not a JSON object re-renders the form with an error.
4. `POST action=apply` reads `proposed_json` and `proposed_stage` and calls `apply_update` with exactly that dict and
   `complete=` and `confirm_warnings=` (the posted `confirm_warnings` checkbox), then redirects to the
   entity's detail page with a success message. Before that, the view plans the proposal again; when the plan has a
   warning or a conflict and the posted `plan_hash` (carried by the review page, ADR 0038 §6) is missing or differs from
   the rows planned at Apply, it re-renders the review with the new plan and "The impacts changed since you reviewed them.
   Review them again." and writes nothing. A `conflict` refusal re-renders the review, an `unconfirmed` refusal
   re-renders the review with "Tick “I have reviewed these impacts” to apply.", a validation failure
   re-renders the form with the errors.

**Stage control.** The edit page of a kind with a stored mark ends with a Stage fieldset: the current stage and a "Mark
as Complete" checkbox whose help text names the fields that stay editable while Complete (`complete_editable_labels`, ADR 0038 §3). The
checkbox is checked when the entity is marked. The field rules read the stage the entity has before the submit, so
reopening an entity and editing its locked fields takes two applies. A task shows no stage control; its stage follows
`status` (ADR 0037), and the update page of a task whose stored status is `SUCCESS` shows a static note that the task is
Complete. A model run's `version`, `config` and `env_deps` are rendered read only (`LOCKED_FORM_FIELDS` in
`entity_form.py`, ADR 0038 §4).

**Stale-form protection.** Every form on the page carries a hidden fingerprint of what the form shows
(`form_fingerprint`: the current `EntityVersion.metadata` fingerprint, which also includes the Complete mark when the
entity is marked). A review, edit or apply whose
fingerprint no longer matches is refused with "This <kind label> changed since you opened it. Reload and
try again."

**UI conventions.** Apply goes through a centered Bootstrap modal, never `confirm()`. Corners are square. The page
extends `base.html` with the project left sidebar. Labels use `kind_labels_singular`, so IFAC shows "Use Case",
"Scenario" and "Tool".

### 5. Entry points on the detail pages

Each kind's detail page has an Actions dropdown. It is shown to Editors and above and contains
`Update <kind label>`, linking to that kind's update route. Delete entries stay in the Danger Zone block gated by
`is_admin` (task delete stays Editor). On `project-overview.html` the Actions menu links to `project_update`; on `project-run-detail.html` (`is_editor`,
Editor on the project) its "Project" section links to `project_run_update`; on `project-team-detail.html` (`is_editor`) it links to `project_team_update`; on `project-model-detail.html` (`is_editor`) it links to `project_model_update` (ADR 0033 §7); on `project-model-run-detail.html` (`is_editor`) it links to `project_model_run_update` (ADR 0034 §3); on `project-dataset-detail.html` (`is_editor`) it links to `project_dataset_update` (ADR 0035 §3); on `project-task-detail.html` (`is_editor`) it links to `project_task_update` (ADR 0036 §4).

### 6. Family handling

The per-kind validators are the ones `DefaultValidator` delegates to; `IfacValidator` inherits them, so both families
validate a kind with the same validator and schema. IFAC's `UseCaseSchema` is not used by any validator, so IFAC's
project form and apply path use `ProjectSchema`. Wiring a family-specific schema for a kind is a separate decision.

Impact rules come from `get_update_policy_class(family)` (`pipes/family/utils.py`). A family whose own `policies`
module does not exist falls back to the Default family's `DefaultUpdatePolicy`; IFAC has no policies module and
inherits Default's kinds and validators, so IFAC edits get Default's impact rules. Any other import error raises.

### 7. Embed mode and UI-only keys

`EntityUpdateBaseView` serves its flow inside an iframe of the same origin (ADR 0031 §4). `embed=1` in the query string
or the form selects the subclass's `embed_template_name` (`entity-update-embed.html` for `ProjectUpdateView`,
`ProjectRunUpdateView`, `ProjectTeamUpdateView`, `ProjectModelUpdateView`, `ProjectModelRunUpdateView`, `ProjectDatasetUpdateView` and `ProjectTaskUpdateView`; a view without one answers 404), sends `X-Frame-Options: SAMEORIGIN` on every embed response
through `xframe_options_sameorigin` (all other responses keep `DENY`), and carries `embed=1` through review, edit, apply
and error re-renders as a hidden input. A successful Apply renders the subclass's `done_template_name` (default
`entity-update-done.html`), which posts an `applied` message to `window.parent`, instead of redirecting to the success
URL. The full page and the embed page both include `partials/entity-update-body.html`.

A top-level metadata key that starts with `_` is UI-only. `strip_ui_keys` drops it from the proposed metadata in
`apply_update`, `plan_update` and `plan_changes`: it is dropped before comparing, planning, validating and saving in
`apply_update`, and before planning in `plan_update` and `plan_changes`, whichever surface sends it. The review step's
field validation runs on the dict read from the form, which can still carry a stored `_` key; the schema ignores it.

### 8. Impact rules

What a change means is decided by ADR 0038: a field's type (Structural, Key Non-structural, Non-structural), the entity's
stage and the kind's named exceptions give `info`, `warning` or `conflict` rows (`pipes/family/contrib/default/policies/field_rules/`,
`evaluate`), the date rule (`pipes/family/common/date_range.py`) gives the date rows, and the kind policies add the graph
rules (ADR 0015 §7). A `warning` is applied only after the user confirms it (§4); a `conflict` blocks the apply. A change
that leaves existing runs outside the new project dates is reported by the date rule (ADR 0038 §5). Config intake, which
validates a whole document, rejects the same data; the update path follows ADR 0015.

### 9. Persistence

No migration. Metadata stays JSON in place on the current `EntityVersion`.

---

## Alternatives Considered

- **Embed the React `AttributePanel` on each detail page.** Shares the most UI code, but adds a React island to
  server-rendered pages and has no schema-driven form. Rejected.
- **A form that calls the existing JSON endpoints from Alpine.js.** Least backend work, but schema lookup and
  validation stay inside the API views, and server-side form errors are awkward. Rejected.
- **Reuse the catalog form builder and field partial.** Rejected: project and catalog code stay separable, and the
  catalog builder is tied to catalog schemas, curation and its own submission wrapper.
- **Validate through the family orchestrator (`DefaultValidator` / `IfacValidator`).** Rejected: it validates a whole
  config document, needs parent context for non-project kinds and has no per-kind lookup, so it does not fit one
  entity's metadata.
- **Build all six kinds in one change.** Rejected: each kind has its own schema, nested shapes, URL and detail page.
  The kind-agnostic infrastructure is built and proven on `project` first.
- **Store the validator's normalised dump on apply.** Rejected: it would rewrite untouched fields, so a field the user
  did not touch would change.

---

## Consequences

- Every enabled kind is validated and impact-planned by the same code, whether the form is opened from the detail page
  or from the pipeline drawer.
- Under IFAC, an enabled kind is validated on apply instead of being skipped.
- The project and catalog apps each own their schema-driven form code, with a similar shape and no shared import. A
  change to how nested schema fields are described must be considered in both places.
- Adding a kind is a bounded task: a validator-map entry, a view subclass, a route, an Actions entry, and tests.
- A kind whose collaborators are bound on the project (not on the entity itself) is authorised through its owning
  projects, so the form and the pipeline panel's Edit button grant the same people access.
- A change to a locked field of a Complete entity produces a `conflict` row, which disables Apply on the form (ADR 0037, ADR 0038); a plan with a `warning` row is applied only after the user ticks the confirm checkbox.

---

## Related

- ADR 0004 — Domain entity graph
- ADR 0007 — Default family kinds and hierarchy
- ADR 0008 — Validator design
- ADR 0009, ADR 0010 — Pipeline viewers
- ADR 0011 — Family context
- ADR 0015 — Entity attribute update with impact plan
- ADR 0038 — Update policies: field types, stage rules and impact severity
- ADR 0031 — Pipeline node panel: structured view and embedded update drawer
- ADR 0032, ADR 0033, ADR 0034, ADR 0035, ADR 0036 — Team, model, model run, dataset and task pages
- ADR 0016, ADR 0029 — Catalog schema-driven metadata form (the pattern this ADR follows)
