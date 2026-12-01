# ADR 0038 — Update Policies: Field Types, Stage Rules and Impact Severity

**Date:** 2026-12-01
**Updated:** 2026-12-01
**Status:** Accepted

---

## Context

The update flow (ADR 0015, ADR 0030) validates a proposed change and lists its impacts; ADR 0037 gives every entity a
stage (Planning, In Progress, Complete) and locks a Complete entity outside a short allowlist. Most per-kind policy
classes are empty or hold only date rules. The team's meeting notes and policy drafts
(`docs/policies/update/*.md`, `UpdateFields.json`) define how an update should behave by *what is changing* and *how far
the entity has progressed*:

- Every metadata field is **Structural** (changes structure, relationships or execution meaning), **Key Non-structural**
  (changes mappings or necessary project information) or **Non-structural** (descriptive only).
- The outcome follows from the field type and the entity's stage, with per-field exceptions, and ends in one of
  *Allow*, *Allow after an impact plan*, *Block*, or *Clone / archive / new version*.

The update form (`EntityUpdateBaseView`, hosted in the pipeline's edit drawer) is the only surface that validates,
plans and applies an entity change; its review step shows the impact plan (§6, §10). The notes also describe
capabilities the system does not have: cloning a project, run or model, an inactive/archived
state, dataset versioning, an `invalid` flag on runs, notifications, and batch editing of downstream dates. The update
flow can apply a change, or refuse it; it cannot do those.

---

## Decision

### 1. Scope

This ADR defines **Allow, impact plan and Block**. Every other outcome in the notes is a *named outcome*: a Block row
says what the user should do instead (for example "create a new project run"), and the capability itself is left to
its own ADR. Named outcomes: clone project / project run / model run / model, archive or inactive status and soft
removal of a person from finished work, new dataset version, `invalid` flag on runs and the "new runs needed"
workflow, add sensitivity case, relink a dataset to a model run, new-assignee and schedule-change notifications, an
explicit "rename scenario" control, an explicit "Has the data changed?" question, a separate Planning stage for model
runs, batch or suggested edits of downstream dates, handoff-consumer detection, and access-group (collaborator)
changes, which live outside the metadata update flow.

### 2. Field types

Each field of a kind's schema has one type. The classification is the package
`pipes/family/contrib/default/policies/field_rules/`: one module per kind maps each schema field name to its type and
holds that kind's named exceptions (§4), and `field_rules/__init__.py` holds the engine. `docs/policies/update/UpdateFields.json` stays as the team's reference; a test compares it
with the module for every field both list and fails on a disagreement. A test also fails when a schema field has no
type. A field added to a schema without a type counts as Structural.

| Kind | Non-structural | Key Non-structural | Structural |
|---|---|---|---|
| project | `title`, `description` | `name`, `assumptions`, `sensitivities`, `milestones`, `owner` | `requirements`, `scenarios`, `scheduled_start`, `scheduled_end` |
| project run | `description` | `name`, `assumptions` | `requirements`, `scenarios`, `scheduled_start`, `scheduled_end`, `topology`* |
| model | `display_name`, `type`, `description`, `other`* | `name`, `modeling_team`, `assumptions` | `requirements`, `scheduled_start`, `scheduled_end`, `expected_scenarios`, `scenario_mappings` |
| model run | `description`, `notes` | `name`, `version`, `assumptions`, `source_code`, `config`, `env_deps` | – |
| dataset | `display_name`, `description`, `previous_version`, `location`, `registration_author`, `relevant_links`*, `comments`*, `resource_url`*, `other`* | `name`, `version`, `data_format`, `schema_info`, `weather_years`, `model_years`, `units`, `temporal_info`, `spatial_info`, `scenarios`*, `sensitivities`*, `source_code` | `hash_value` |
| task | `name`, `description`, `label`*, `notes`*, `logs`* | `assignee`, `status`, `steps`, `source_code`, `input_parameters`*, `output_values`* | `scheduled_start`, `scheduled_end`, `completion_date`, `input_datasets`*, `output_datasets`* |

`*` marks a field the team's JSON does not list; its type is this ADR's proposal. The JSON lists fields that the schemas
do not have (`Leads`, `Version Status`, handoff `name`, `from_model_run` and `submission_date`, the model run
`input/output dataset`); they are not added. `source_code` of a dataset is typed Key Non-structural, like the model
run's (proposed).

### 3. Outcome by type and stage

The stage is the one of ADR 0037, read before the submit. Rows are produced only for fields whose value changed
(a field left out of the submitted metadata counts as changed). A change that touches only the stage is always allowed.

| Type | Planning | In Progress | Complete |
|---|---|---|---|
| Non-structural | no row | no row | no row |
| Key Non-structural | `info` | `warning` (team notice) | `conflict` |
| Structural | `info`, lists the affected entities | `warning`, `conflict` when it touches a Complete descendant | `conflict` |

Where a descendant list is needed and the field's effect cannot be located (for example `requirements`), every
descendant counts as touched. Kinds with no stage (team, catalog kinds) carry no rule.

### 4. Named exceptions and per-field rules

An exception replaces the generic row of §3 for one field. Each is a function in the kind's `field_rules` module, and each is listed
here.

| Kind.field | Rule |
|---|---|
| project, project run, model, dataset `name` | Allowed at every stage (the policy rows say "any stage"; proposed for model and dataset). Project and project run: `info` listing the number of entities under it. Model rename keeps its In Progress warning for project runs whose `topology` names the old model; dataset rename keeps its warning for tasks of the model run that list the old name. |
| project `owner` | Allowed at every stage, `info`. |
| project `milestones` | Compared per milestone (by name). Complete: a name or description change is allowed, a date change, an added or a removed milestone is a `conflict`. In Progress: changing or removing a milestone whose old date is before the clock's today is a `warning`, any other change `info`. Planning: `info` and the plan lists the other milestones. The clock is a parameter of the policy so the rule is testable. |
| project `scenarios`, `requirements` | Scenario names are compared as names, so a rename is a removal plus an addition. Added name: Planning `info`, In Progress `warning`, Complete `conflict`. Removed or renamed name: Planning `info`, In Progress `warning`, Complete `conflict`; each lists the project run scenarios and the model `scenario_mappings` that still use the old name. `requirements`: Planning `info`, In Progress `conflict` (the project has started), Complete `conflict` (proposed). |
| project run `topology` | Compared per handoff (by `from_model` and `to_model`). A change to either model name or to a handoff date is Structural. A change to a handoff `description` or `notes` is Non-structural. Handoff dates use the upward date rule of §5. |
| model `modeling_team` | Allowed at every stage. Planning: `info`. In Progress and Complete: `warning` listing the tasks under the model, whose assignees may need updating. |
| model `requirements` | Planning `info`. In Progress with model runs: `warning` listing the model runs, datasets and tasks under the model ("produced under the old requirements"); nothing is flagged invalid. Complete: `conflict`. |
| model run `version`, `config`, `env_deps` | `conflict` at every stage. A model run is In Progress from the start (ADR 0037), so the fields are fixed once it exists; the message names "clone the model run" as the way forward. |
| model run `source_code` | In Progress: `warning`. Complete: `conflict`. |
| dataset `hash_value` | The data-changed signal (the user-entered hash). A change with no started dependent task: `warning`. With a dependent task In Progress or Complete: `conflict`. Complete dataset: `conflict`. The plan shows old and new hash. The message names "create a new dataset version". A dataset's dependents are the tasks under it through `used`; handoff consumers are not detected, because handoffs name models and carry no dataset id. |
| dataset other fields, hash unchanged | By type (§3). `location`, `description` and the other Non-structural fields are always allowed. |
| task `status` | Allowed at every stage, so a task can always be reopened. Leaving `SUCCESS`: `warning` listing the task's model run and dataset. Other changes: `info`. |
| task `assignee` | By type (§3): Complete `conflict`. The new-assignee notification is a named outcome. |
| task `completion_date`, `scheduled_start`, `scheduled_end` | `completion_date` has no range rule: Planning and In Progress `info`, Complete `conflict`. Task dates use the upward date rule (§5). |
| task `input_datasets`, `output_datasets` | Newly listed names that the task's model run does not produce: `warning` (In Progress), as today. Otherwise by type. |

### 5. Date rule (project, project run, model, task)

One shared helper, `pipes/family/common/date_range.py`, decides every date row. Only project runs, models and tasks
carry dates; model runs and datasets have none.

- **Narrowing downward** (project over runs, models, tasks; project run over models, tasks; model over tasks). End
  moved earlier: a descendant that is Planning gives `info`, In Progress `warning`, Complete `conflict`. Start moved
  later: a descendant that is In Progress or Complete and started before the new start gives `conflict`, a Planning
  one `info`.
- **Extending**: the end moved later or the start moved earlier gives one `info` row, no per-descendant rows.
- **Upward** (a run, model or task whose new date falls outside the date range of an ancestor that carries dates, and
  a handoff outside its project run): Planning `info`, In Progress `warning`.
- **Complete entity**: any date change is a `conflict` by §3.

The existing date comparisons (`[:10]` date text, both directions) keep their message texts.

### 6. Severity

`ImpactRow.impact` has three values: `info`, `warning`, `conflict`.

- `info`: listed in a neutral colour; no step.
- `warning`: listed in amber. Apply stays disabled until the user ticks "I have reviewed these impacts"
  (review page and apply modal). `apply_update` takes `confirm_warnings`; a plan with a warning and no
  confirmation is refused (`reason='unconfirmed'`) and writes nothing.
- `conflict`: listed in red. Apply is disabled. The row's message names what to do instead.

The plan only **lists**. It never edits another entity: the user changes downstream entities one by one from the
plan's links (batch or suggested edits are a named outcome).

### 7. Work started and completed

For a Structural rule that depends on progress: *work started* means a descendant is In Progress or Complete;
*work completed* means a descendant is Complete (the derived stages of ADR 0037, one `stages_for` call per review).

### 8. Policy structure

- The `field_rules` package holds the types, the §4 exceptions and `evaluate(kind, stage, changed_fields, current, proposed,
  context)`; `context` carries the clock and loaders for descendant stages and metadata (set-based, bounded queries).
- A shared policy base applies `evaluate` for the kind; each kind policy adds the graph rules it already has (model
  rename, dataset rename, task dataset lists, team rename) and the §5 date rule.
- The generic Complete lock of ADR 0037 (`COMPLETE_EDITABLE`, `complete_lock_rows`) is replaced by §3: Complete
  blocks every changed field that §3 and §4 do not allow. The stage-only submit and the reopen path
  (`status` of a task) stay allowed.
- `entity_update.py` stays the only enforcement point; the update form and the pipeline drawer, which hosts it, behave alike.

### 9. Implementation order

Graph order: shared pieces (severity, confirm, `field_rules` skeleton and tests), project, project run, model, model
run, dataset, task. Each kind ships its rule table tests (one test per row of its table in this ADR) and its docs.

### 10. Where the plan is shown and applied

- **The review step of the update page** is the one place that shows the impact plan: a Changes table (field, from,
  to) and an Impacts table (entity, kind, field, current value, severity, message), ordered `conflict`, `warning`,
  `info`. The pipeline's edit drawer hosts this page, so a pipeline edit shows the same plan.
- **`apply_update`** (`pipes/domain/helpers/entity_update.py`) is the only function that validates, plans and writes a
  metadata change. The update page is its only caller.
- **The pipeline's attribute panel** shows a node's fields (read only) and a stage badge, and its Edit button opens the
  drawer. It does not edit, plan or apply.
- **Not part of the system:** an inline node editor in the panel, a panel-level impact list with its own Apply
  button, node highlighting of affected entities, and the HTTP endpoints `/api/pipeline/impact/<pk>/`,
  `/api/pipeline/apply/<pk>/` and `/api/pipeline/metadata/<pk>/`. Highlighting affected entities on the canvas is a
  named outcome for a later ADR.

---

## Alternatives Considered

- **Read `UpdateFields.json` at runtime.** The team edits data only, but the JSON needs schema field names and the
  unclassified fields first, and stops being a readable document. Rejected for a module checked against the JSON.
- **Keep the ADR 0037 allowlist and use types only for In Progress.** Two sources of truth for the Complete lock.
  Rejected.
- **Two severities (`warning`, `conflict`).** A harmless date extension would look as serious as a risky change, and
  nothing would distinguish "read it" from "confirm it". Rejected.
- **Build clone, archive and dataset versioning in the same round.** Three new capabilities before the rules are proven.
  Rejected; each is a named outcome.
- **Batch edit of downstream dates from the plan.** Needs a lock check and revalidation per downstream edit and an
  editable plan modal. Rejected for a later ADR.
- **Keep the panel's inline editor and the three pipeline endpoints.** No UI code reaches them, because every node kind
  opens the update drawer, and nothing outside the repository calls them. Each would need the severities, the confirm
  step and the new rules, and a second route that applies a change is a second way around the lock. Rejected.
- **Count only Complete descendants as work.** The In Progress rows would never trigger. Rejected.
- **Stored `invalid` flag, stored "dataset registered" flag, explicit "data changed" question.** New stored state and
  screens. Rejected; named outcomes.

---

## Consequences

- `ImpactRow`, the review template, the apply modal and `apply_update` change: a plan with a warning needs
  `confirm_warnings`. Every existing policy warning (ADR 0037) now needs the confirm tick.
- The ADR 0037 Complete allowlist is superseded. `title` of a project and `name` of a task become editable on a
  Complete entity; every Key Non-structural field and every Structural field is locked, with the exceptions of §4.
- A model run's `version`, `config` and `env_deps` cannot be edited after creation until the clone outcome exists;
  correcting a typo means deleting and recreating the run.
- A model with no model runs is Planning; its Structural edits are `info`. A project or run that has any model run is
  In Progress, so project `requirements` cannot change once work exists.
- Handoff consumers of a dataset are not detected; a hash change can be applied while a downstream model uses the data.
- There is one route from a proposed change to a saved one (the update page's review and apply steps). A script that
  edits metadata must use the update page; there is no JSON endpoint for it.
- Affected entities are not highlighted on the pipeline canvas; the plan is read in the drawer.
- The classification module is the one reviewed place to change a field's type. A new schema field must be typed or the
  test fails.
- Task `status` stays editable at every stage; a Complete task is reopened by changing it.

---

## Related

- ADR 0015 — Entity attribute update with impact plan
- ADR 0030 — Entity update flow
- ADR 0037 — Entity stage (this ADR supersedes its Complete allowlist)
- `docs/policies/update/` — the team's policy drafts and field list
