# ADR 0038 — Update Policies: Field Types, Stage Rules and Impact Severity

**Date:** 2026-12-01
**Updated:** 2026-12-01
**Status:** Accepted

---

## Context

The update flow (ADR 0015, ADR 0030) validates a proposed change and lists its impacts; ADR 0037 gives every entity a
stage (Planning, In Progress, Complete). This ADR holds the rules that say what a change means. The team's meeting notes
and policy drafts (`docs/policies/update/*.md`, `UpdateFields.json`) define how an update should behave by *what is changing* and *how far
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
`pipes/family/contrib/default/policies/field_rules/`: one module per kind (`project.py`, `project_run.py`, `model.py`,
`model_run.py`, `dataset.py`, `task.py`) maps each schema field name to its type in `TYPES` and holds that kind's named
exceptions (§4) in `RULES`, and `field_rules/__init__.py` holds the engine (§8). `docs/policies/update/UpdateFields.json`
is the team's reference; `pipes/family/tests/test_field_types.py` compares it with the modules for every field both list
and fails on a disagreement, and fails when a schema field has no type. A field that is not in `TYPES` (a key of another
family's schema, or a field added to a schema without a type) counts as Structural.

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
`input/output dataset`, task `Type`); they are not added. `source_code` of a dataset is typed Key Non-structural, like the model
run's (proposed).

### 3. Outcome by type and stage

The stage is the one of ADR 0037, read before the submit. Rows are produced only for fields whose value changed. The
changed fields are the union of the keys of the stored and the proposed metadata, so a stored key that a full proposal
omits counts as changed (it is dropped when the proposal is stored); a top-level `_` key is never a change. A change that
touches only the stage is always allowed.

| Type | Planning | In Progress | Complete |
|---|---|---|---|
| Non-structural | no row | no row | no row |
| Key Non-structural | `info` | `warning` (team notice) | `conflict` |
| Structural | `info` | `warning` | `conflict` |

The row is on the edited entity and names the field, its type and the stage. A named exception (§4) gives the rows for its
field in place of this one, and so does the date rule (§5) for `scheduled_start` and `scheduled_end`. Some exceptions grade the row by
the stage of a descendant (§7) or list the entities a change touches, which the generic row does not. An entity with no
stage (team, catalog kinds) and a kind without field rules carry no rule.

While an entity is Complete, every Key and Structural field is locked except the fields whose exception allows it
(§4); the Non-structural fields stay editable. The Stage fieldset's help line names them, from
`complete_editable_labels(kind)`:

| Kind | Editable while Complete |
|---|---|
| project | `description`, `name`, `owner`, `title`, and the name and description of a milestone |
| project run | `description`, `name`, and the description and notes of a handoff |
| model | `description`, `display name`, `modeling team`, `name`, `other`, `type` |
| model run | `description`, `notes` |
| dataset | `comments`, `description`, `display name`, `location`, `name`, `other`, `previous version`, `registration author`, `relevant links`, `resource url` |
| task | `description`, `label`, `logs`, `name`, `notes`, `status` |

A task has no stored mark and so no Stage fieldset; the update page of a task whose stored `status` is `SUCCESS` shows a
static note, "This task is Complete (status SUCCESS). Its structural and key fields are locked; change the status first to edit them."

### 4. Named exceptions and per-field rules

An exception gives the rows of one field in place of the generic row of §3. Each is a function in the kind's `field_rules` module,
registered in its `RULES`, and each is listed here. A rule that lets its field change while the entity is Complete is
marked `@complete_allowed`; a rule that lets part of its field change is marked `@complete_partly_allowed(note)` and its
field is not in `complete_editable(kind)`.

| Kind.field | Rule |
|---|---|
| project `name` | Allowed at every stage (`@complete_allowed`); `info` that gives the number of entities under the project. |
| project run `name` | Allowed at every stage (`@complete_allowed`); `info` that gives the number of models and tasks under the run. |
| model `name` | Allowed at every stage (`@complete_allowed`); `info`. While the model is In Progress, `ModelUpdatePolicy` adds a `warning` on each project run whose `topology` names the old model name. |
| dataset `name` | Allowed at every stage (`@complete_allowed`); `info`. While the dataset is In Progress, `DatasetUpdatePolicy` adds a `warning` on each task of the dataset's model run that lists the old name in `input_datasets` or `output_datasets`, one row per task. |
| project `owner` | Allowed at every stage (`@complete_allowed`); `info`. |
| project `milestones` | Compared per milestone, matched by name (`@complete_partly_allowed`). A milestone with the same name and another description or date is an edit. A removed and an added milestone with the same date are one rename; removals and additions with the same description are paired first across all of them, then the rest by position, so the pairing does not depend on the order of the additions. Every other removal is a removal and every other addition an addition. A reorder is no change. Complete: a rename or a description change is `info`; a date change, an added or a removed milestone is a `conflict`, and so is any other difference between matched milestones (an extra key, the date text as written, for example a changed time part): each matched milestone is compared exactly except `name` and `description`. In Progress: changing or removing a milestone whose old date is before the clock's today is a `warning`, any other change `info`. Planning: `info`, and the message lists the other milestones. The clock is `Context.today`, a parameter so the rule is testable. A list that cannot be compared per milestone (an entry that is not an object, a missing or duplicate name) gets the generic Key row. |
| project `scenarios` | Scenario names are compared as names, so a rename is a removal plus an addition. Each added name and each removed name gives one row: Planning `info`, In Progress `warning`, Complete `conflict`; a removal row lists the project runs (`scenarios`) and the models (`scenario_mappings`) below the project that still use the name. A change to a scenario that keeps its name (its description) gives the generic Structural row. A reorder is no change. |
| project run `scenarios` | The same rule on the run's list of names: a removal row lists the models of the run whose `scenario_mappings` still use the name; a duplicate added or dropped gives the generic Structural row; a reorder is no change. |
| project `requirements` | Planning `info`. In Progress `conflict` (a project run below it is In Progress or Complete; the message says to create a new project). Complete `conflict`. |
| project run `requirements` | One row on the run by stage (Planning `info`, In Progress `warning`, Complete `conflict`) that lists the models of the run (cut after ten names). |
| project run `topology` | Compared per handoff link, matched by `from_model` and `to_model` (entries with the same pair are one link). A link added or removed is one Structural row. Inside a link, identical handoffs (description, start, end, notes) match first wherever they stand; the rest match by position among themselves; what is left over is an added or a removed handoff. A matched handoff whose `scheduled_start` or `scheduled_end` changed is one Structural row. Each Structural row is graded by stage (Planning `info`, In Progress `warning`, Complete `conflict`). A change to a handoff `description` or `notes` alone gives no row (`@complete_partly_allowed`); swapping identical handoffs is no change. At Complete the topology is also compared exactly except those two handoff keys, in any order of entries and handoffs: an extra key on an entry or a handoff, a date written differently (a changed time part) or an extra empty entry for an existing pair is a `conflict`. Outside Complete, each date of an added handoff and each changed date of a moved handoff that falls outside the run's own proposed range (an absent bound is open) gets one more row (Planning `info`, In Progress `warning`; the upward rule of §5). A value that cannot be read as handoffs gets the generic Structural row. |
| model `modeling_team` | Allowed at every stage (`@complete_allowed`). Planning: `info`. In Progress and Complete: `warning` that lists the tasks under the model, whose assignees may need updating. |
| model `requirements` | Planning `info`. In Progress: `warning` that lists the model runs, datasets and tasks under the model ("produced under the old requirements"; nothing is flagged invalid). Complete: `conflict`. |
| model `expected_scenarios`, `scenario_mappings` | Compared as model scenario names (`model_scenario` for the mappings), so a rename is a removal plus an addition. A change that adds or removes a name gives one row for the field (Planning `info`, In Progress `warning`, Complete `conflict`), whose message names the added and removed scenarios. Outside Complete it lists the datasets below the model whose `scenarios` still use a removed name that the other field does not keep either; when the other field keeps every removed name the message says so, and when a removal mixes a name that is gone from both fields with a name the other field keeps, the message names each scenario and says which is gone and which is still kept by which field. A change that adds or removes no name (an edited mapping, a duplicate) gives the generic Structural row; a reorder is no change. |
| model run `version`, `config`, `env_deps` | `conflict` at every stage. A model run is In Progress from the start (ADR 0037), so the fields are fixed once it exists; the message names "clone the model run" (or creating a new one) as the way forward. The update form shows them read only (`LOCKED_FORM_FIELDS` in `entity_form.py`, tied by a test to these rules), and a posted value still reaches the review and conflicts. |
| model run `source_code`, `assumptions`, `name` | By type (§3): In Progress `warning`, Complete `conflict`. |
| dataset `hash_value` | The data-changed signal (the user-entered hash), compared exactly: surrounding whitespace and case are changes, and only a missing hash and `''` are equal. Complete: `conflict`. In Progress: `conflict` when a task under the dataset is In Progress or Complete (a task with status `FAILURE` is In Progress, so it counts), else `warning`. Planning: `info` (a dataset is never Planning). The message shows the old and the new hash and names "create a new dataset version". A dataset's dependents are the tasks under it through `used`; handoff consumers are not detected, because handoffs name models and carry no dataset id. |
| dataset other fields, hash unchanged | By type (§3). `location`, `description` and the other Non-structural fields are always allowed. A submit that changes `hash_value` and a Non-structural field has one impact row, for the hash. |
| task `status` | Allowed at every stage (`@complete_allowed`), so a task can always be reopened. Leaving `SUCCESS` (compared trimmed and upper-cased): `warning` that lists the task's model run and dataset. Other changes: `info`. |
| task `assignee` | By type (§3): Complete `conflict`. The new-assignee notification is a named outcome. |
| task `completion_date` | No range rule: Planning and In Progress `info`, Complete `conflict`. |
| task `scheduled_start`, `scheduled_end` | The date rule (§5). |
| task `input_datasets`, `output_datasets` | By type (§3), except for one more row. While the task is In Progress, `TaskUpdatePolicy` gives one `warning` for each newly listed name that a model run above the task does not produce. The field rule gives no row when those unknown names are the whole change to the list; any other change in the list (a removal, a reorder, a known name added) also gives the generic Structural row, so a real change is never silent and no name is reported twice. A name listed twice is reported once. |
| project `assumptions`, `sensitivities`; project run and model `assumptions`; dataset and task Key fields | By type (§3). |

### 5. Date rule (project, project run, model, task)

One shared module, `pipes/family/common/date_range.py` (`date_impacts`), decides every date row; no policy compares dates
itself, and the engine calls it once for `scheduled_start` and `scheduled_end` together. Only project runs, models and
tasks carry dates below or above another entity; model runs and datasets have none. Dates compare as `YYYY-MM-DD` text,
and a row is produced only for a date the proposal changes, so editing another field never repeats an old clash.

- **Narrowing downward** (project over runs, models, tasks; project run over models, tasks; model over tasks). A
  descendant that carries the date gets a row only if it falls outside the new range. End moved earlier: a descendant
  whose end is after the new end gives `info` when Planning, `warning` when In Progress and `conflict` when Complete.
  Start moved later: a descendant whose start is before the new start gives `info` when Planning and `conflict` when In
  Progress or Complete. The descendant stages come from one `stages_for` call.
- **Upward** (a project run, model or task whose new date falls outside the date range of an ancestor that carries dates,
  one row per offending ancestor): Planning `info`, In Progress `warning`. The check runs whenever the date changes, so
  a breach that already exists still warns when the date moves but stays outside the ancestor's range.
- **Extending, and any change that touches nothing**: a changed date that has no descendant row and no upward row gives one
  `info` row on the entity itself per changed field. This covers the end moved later, the start moved earlier, a bound
  set or cleared, and a narrowing that leaves every descendant inside. An extension that also breaches an ancestor
  gives the upward row and no `info` row.
- **Complete entity**: every changed date is a `conflict` (one row per field), whatever its direction.
- **Handoffs** (a handoff date against its project run) are checked by the `topology` rule (§4) for the handoffs the
  proposal adds or changes. Narrowing the run's own range past a handoff that is unchanged gives no handoff row
  (known limit).

### 6. Severity

`ImpactRow.impact` has three values, `info`, `warning` and `conflict` (`IMPACT_LEVELS` in `pipes/domain/impact.py`; any
other value raises `ValueError`). `ImpactPlan.needs_confirm` is true when a row is a warning; `can_apply` is false when a
row is a conflict; `to_dict` carries both.

- `info`: neutral grey (`#626D72`); no step.
- `warning`: amber (`#F5A623`). The review page shows the checkbox "I have reviewed these impacts" (`confirm_warnings`)
  only when `needs_confirm` and `can_apply`; the Apply button of the page and of the apply modal stay disabled until it
  is ticked (a script, which also runs when a page is restored from the back button). `apply_update` takes
  `confirm_warnings`; a plan with a warning and no confirmation is refused (`reason='unconfirmed'`) and writes nothing.
  The view then shows the review again with "Tick “I have reviewed these impacts” to apply." Marking an entity Complete
  while a descendant is In Progress adds a warning row (ADR 0037 §3), so that mark needs the tick too. The tick belongs
  to the reviewed plan: both forms of the review page carry a hidden `plan_hash` (`plan_hash(plan)` in
  `entity_update.py`, a short hash of the rows' severity, entity, field and message). When an Apply arrives with a plan
  that has a warning or a conflict and the posted hash is missing or differs from the freshly planned rows (a
  descendant started between the review and the Apply, for example), the view shows the review again with the new plan and
  "The impacts changed since you reviewed them. Review them again." and writes nothing. A plan with only `info` rows
  or none applies without the hash.
- `conflict`: red (`#DC3545`). Apply is disabled and the page says "These changes have conflicts and cannot be applied.
  Go back and adjust them."; when the plan also has
  warnings it adds that they can be confirmed once no conflict is left, and no checkbox is shown. The row's message names
  what to do instead.

`apply_update` refuses in this order: `conflict`, `invalid` (a validation error), `unconfirmed`.

The review page's table is headed "Impacts" and says "Nothing else is affected." when it has no row. It is ordered `conflict`, `warning`, `info` (rows keep the engine's order within a severity). The
severity cell is a badge with the severity word, rendered by `impact_badge` in
`pipes/project/templatetags/impact_tags.py`, whose `SEVERITY_COLOURS` is the only place that holds the three colours. A
legend line sits under the table heading: "info: no step needed · warning: confirm to apply · conflict: cannot apply".

The apply modal states the number of changed fields, and then, from the count of rows that are a warning or a conflict,
"N impact(s) is/are flagged above as a warning or conflict." (rows are counted, not entities, because a field-level
conflict is a row on the edited entity itself), or "None of the impacts above is a warning or conflict." when the plan
has only `info` rows; it says nothing when the plan has no impacts.

The plan only **lists**. It never edits another entity: the user changes downstream entities one by one from the
plan's links (batch or suggested edits are a named outcome).

### 7. Descendant stages

A rule that depends on how far work has progressed reads the stages of the hierarchy descendants (ADR 0037's derived
stages) from `Context.descendant_stages`, one `stages_for` call per review shared by every rule. *Work started* means a
descendant is In Progress or Complete; *work completed* means a descendant is Complete. The rules that read them are the
date rule's downward rows (§5) and the dataset `hash_value` rule (a task under the dataset that is In Progress or
Complete). Project `requirements` reads the project's own stage, which is In Progress exactly when a project run below it
has started.

### 8. Policy structure

- The `field_rules` package holds the types, the §4 exceptions and the engine. `field_rules/__init__.py` has:
  - `FieldType` (`STRUCTURAL`, `KEY`, `NON_STRUCTURAL`) and `field_type(kind, name)`, which gives Structural for a field
    that is not listed;
  - `Context`, a dataclass with `entity` and `today` that loads on first use, once per review and set-based, the
    `descendants`, their `descendant_stages`, the dated descendants and their metadata (`dated_descendants`,
    `descendant_metadata`), the stored `dataset_metadata` of the datasets below the entity, the dated ancestors and their
    metadata (`dated_ancestors`, `ancestor_metadata`) and `run_dataset_names` (the dataset names each model run above
    the entity produces), plus `kind_label(entity)`;
  - `changed_fields(current, proposed)`, `type_rows` (the generic row of §3), `impact_row` and `listed` (names cut after
    ten with "and N more") for the rules, and `BY_STAGE`;
  - `evaluate(entity, stage, current, proposed, ctx)`, which takes the changed fields in name order and sends each to the
    date rule (the date fields of a project, project run, model and task), to the kind's `RULES` entry, or to
    `type_rows`; it returns no row for an entity with no stage or a kind without field rules;
  - `complete_allowed`, `complete_partly_allowed`, `complete_editable(kind)` (the Non-structural fields plus the fields
    whose exception is `@complete_allowed`) and `complete_editable_labels(kind)` (the same names for the help line, plus
    each partly allowed field with its qualifier, for example "milestones (only the name and description of a
    milestone)").
  A rule is called as `rule(entity, stage, field, current, proposed, ctx)` and returns a list of `ImpactRow`.
- `plan_changes` runs the `ImpactAnalyzer` (the graph rules below) and then `evaluate`, and appends both sets of rows; a
  `conflict` row from either makes the plan unappliable.
- `BaseUpdatePolicy` (`pipes/family/common/policies.py`) carries the entity's `stage` and `in_progress`. The kind
  policies add only the graph rules that need another entity: `ModelUpdatePolicy` (the rename warning for project runs),
  `DatasetUpdatePolicy` (the rename warning for tasks), `TaskUpdatePolicy` (the unknown dataset names) and
  `TeamUpdatePolicy` (a renamed team warns each model that names it as `modeling_team`, at any stage).
  `ProjectUpdatePolicy`, `ProjectRunUpdatePolicy` and `ModelRunUpdatePolicy` hold no rule of their own.
- `ImpactAnalyzer` walks the descendants only for a policy that overrides `check_as_upstream` (today `TeamUpdatePolicy`)
  and the ancestors only for one that overrides `check_as_downstream` (`ModelUpdatePolicy`, `DatasetUpdatePolicy`,
  `TaskUpdatePolicy`); a policy that overrides neither costs no query per descendant. The descendants' current metadata is
  loaded in one query, and `TeamUpdatePolicy` reads the team's stored name and its direct targets once per review, so the
  number of queries does not grow with the number of descendants.
- The graph warnings of the model, dataset and task policies fire only while the changed entity is In Progress, so
  renaming a Complete model or dataset gives one `info` row and no warning to the project runs or tasks that still use
  the old name; the team rename warning fires at any stage.
- The Complete lock is the engine's Complete column of §3 and the exceptions of §4. The stage-only submit and the reopen
  path (`status` of a task) stay allowed.
- `entity_update.py` stays the only enforcement point; the update form and the pipeline drawer, which hosts it, behave alike.

### 9. Implementation order

Graph order: shared pieces (severity, confirm, `field_rules` skeleton and tests), project, project run, model, model
run, dataset, task. Each kind ships its rule table tests (`pipes/family/tests/test_field_rules_<kind>.py`, one test per
row of its table in this ADR) and its docs; `test_field_rules_engine.py`, `test_date_range.py`, `test_field_types.py` and
`test_stage_policies.py` cover the engine, the date rule, the classification and the policy rows.

### 10. Where the plan is shown and applied

- **The review step of the update page** is the one place that shows the impact plan: a Changes table (field, from,
  to) and an Impacts table (entity, kind, field, current value, severity, message), ordered `conflict`, `warning`,
  `info` (§6). The pipeline's edit drawer hosts this page, so a pipeline edit shows the same plan.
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

- `ImpactRow`, the review template, the apply modal and `apply_update` carry the three severities: a plan with a warning
  needs `confirm_warnings`. Every policy warning (ADR 0037) needs the confirm tick.
- ADR 0038 supersedes the Complete allowlist of ADR 0037 §4. `title` of a project and `name` of a task are editable on a
  Complete entity; every Key Non-structural field and every Structural field is locked, with the exceptions of §4.
- A model run's `version`, `config` and `env_deps` cannot be edited after creation until the clone outcome exists;
  correcting a typo means deleting and recreating the run. The update form shows the three fields read only.
- A model with no model runs is Planning; its Structural edits are `info`. A project or run that has any model run is
  In Progress, so project `requirements` cannot change once work exists.
- Handoff consumers of a dataset are not detected; a hash change can be applied while a downstream model uses the data.
- Narrowing a project run's own date range past handoffs that the proposal leaves unchanged gives no handoff row.
- A hash edit that only adds or removes surrounding whitespace is a change, graded like any other hash change, because
  the value is stored as posted.
- Config intake can still add children under a Complete entity; it only creates entities and never updates one.
- There is one route from a proposed change to a saved one (the update page's review and apply steps). A script that
  edits metadata must use the update page; there is no JSON endpoint for it.
- Affected entities are not highlighted on the pipeline canvas; the plan is read in the drawer.
- The classification module is the one reviewed place to change a field's type. A new schema field must be typed or the
  test fails.
- Task `status` stays editable at every stage; a Complete task is reopened by changing it, and a task has no Stage
  fieldset, only a static note on the update page of a task whose stored status is `SUCCESS`.

---

## Related

- ADR 0015 — Entity attribute update with impact plan
- ADR 0030 — Entity update flow
- ADR 0037 — Entity stage (this ADR supersedes its Complete allowlist)
- ADR 0033, 0034, 0035, 0036 — Model, model run, dataset and task pages (each points here for the rules of its kind)
- `docs/policies/update/` — the team's policy drafts and field list
