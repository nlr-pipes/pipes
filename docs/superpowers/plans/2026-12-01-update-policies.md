# Update Policies Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the update policies of ADR 0038: every schema field has a type (Structural / Key Non-structural / Non-structural), and the outcome of an edit follows from the field type, the entity's stage and per-field rules, with three impact severities (`info`, `warning` needing a confirm tick, `conflict`).

**Architecture:** A `field_rules` package (one module per kind plus an engine) classifies fields and evaluates a change into `ImpactRow`s. The per-kind policies call the engine and keep their graph rules; one shared date helper decides every date row. `entity_update.py` stays the only enforcement point and gains the `confirm_warnings` step; the ADR 0037 Complete allowlist is replaced by the engine.

**Tech Stack:** Django 5, Pydantic v2 schemas, DRF, Django templates, React panel (prebuilt bundles).

**Spec:** `docs/ADRs/0038-update-policies.md` (Accepted). Read it, ADR 0037 (stage), ADR 0015 and ADR 0030 first, and `docs/policies/update/*.md` + `UpdateFields.json` (the team's drafts).

## Global Constraints

- Severity values, exactly: `info`, `warning`, `conflict`. Stage values: `planning`, `in_progress`, `complete` (ADR 0037).
- Scope: Allow, impact plan, Block only. Clone, archive/inactive, dataset versioning, `invalid` flag, notifications, batch/suggested edits are NOT built; a blocking message may name them as the way forward.
- The plan only lists; it never edits another entity.
- Rows are produced only for fields whose value changed; a field omitted from a full proposal counts as changed; a stage-only submit is always allowed; `_`-prefixed keys never count.
- Non-structural fields: no rows at any stage. A field with no type counts as Structural; a test fails when a schema field has no type.
- Date comparisons keep the `[:10]` date-text semantics and the existing message texts (`pipes/family/common/date_range.py`).
- Only project runs, models and tasks carry dates; model runs and datasets have none.
- The generic Complete lock of ADR 0037 (`COMPLETE_EDITABLE`, `complete_lock_rows`) is replaced by the engine in Task 2; the task `status` reopen path and the stage-only change stay allowed.
- Helpers live in `helpers/` (policies in the family `policies/` package); one view class per file; confirmations are centered modals; square corners (badges excepted); no catalog imports in project/domain code; no change-history wording in docs (CLAUDE.md §5).
- The clock for the milestone rule is a parameter (`today: date`), never read inside the rule.
- Bundles: this series changes no `reactflow/src` file after the pre-task cleanup, so no bundle is rebuilt; the dev watcher rewrites `static/bundles`, so never `git add` bundles.
- Tests: `docker compose exec -e POSTGRES_DB=<unique> app python manage.py test <paths> --settings pipes.settings.local --noinput`; JS `docker compose exec webpack npm test`. Known unrelated failure: `test_overview_admin_gets_descendants_by_kind`.

## Review Focus

- Every row of each ADR §3/§4 table has a test; a row must fire only when its field changed and only at the stages the table names.
- Existing ADR 0037 policy warnings (team rename, model rename, dataset rename, task dataset lists) now need the confirm tick; `apply_update` without `confirm_warnings` returns `reason='unconfirmed'` and writes nothing, never a silent apply.
- A Complete entity: every Structural and Key Non-structural change conflicts except the §4 exceptions; `title` (project) and `name` (task) become editable; reopening a task via `status` still works.
- Query counts stay bounded (descendant stages via one `stages_for` call per review; no per-row queries in the date rule).
- The review table colours `info`, `warning` and `conflict` distinctly; a plan with only `info` rows needs no confirm.

## File Structure

- Create `pipes/family/contrib/default/policies/field_rules/__init__.py` (types, `FieldType`, `changed_fields`, `evaluate`, `Context`), and per-kind modules `project.py`, `project_run.py`, `model.py`, `model_run.py`, `dataset.py`, `task.py` (`TYPES`, `RULES`).
- Modify `pipes/domain/impact.py` (severity, `ImpactPlan.needs_confirm`, analyzer calls), `pipes/domain/helpers/entity_update.py` (`confirm_warnings`, engine replaces the lock), `pipes/domain/helpers/stage.py` (remove `COMPLETE_EDITABLE`/`complete_lock_rows`), `pipes/domain/views/EntityUpdateBaseView.py`, `partials/entity-update-body.html`.
- Modify the kind policies in `pipes/family/contrib/default/policies/`, `pipes/family/common/date_range.py`, `pipes/family/common/policies.py`.
- Tests: `pipes/family/tests/test_field_rules_*.py` (one per kind), `test_field_types.py`, plus per-area additions.

---

### Task 1: Severity levels and the confirm step

**Files:** modify `pipes/domain/impact.py`, `pipes/domain/helpers/entity_update.py`, `pipes/domain/views/EntityUpdateBaseView.py`, `pipes/project/templates/partials/entity-update-body.html`; tests in `pipes/domain/tests/test_impact.py`, `test_entity_update.py`, `test_entity_stage_form.py`.

**Interfaces:**
- Produces: `ImpactRow.impact: Literal['info', 'warning', 'conflict']`; `ImpactPlan.needs_confirm: bool` (true when any row is a `warning`; included in `to_dict()`); `can_apply` stays "no conflict".
- Produces: `apply_update(entity, proposed, user=None, *, complete=None, confirm_warnings=False)`; a plan with a warning and `confirm_warnings=False` returns `ApplyResult(ok=False, reason='unconfirmed', plan=plan)` and writes nothing. A plan with only `info` rows applies without confirmation.
- The review page shows a required checkbox `confirm_warnings` ("I have reviewed these impacts") when `plan.needs_confirm`; Apply (button and modal) is disabled until ticked; the posted checkbox is passed to `apply_update`. Badge colours: `info` grey `#626D72`, `warning` amber `#F5A623`, `conflict` red `#DC3545`.

- [ ] Tests first: severity validation (an unknown value is refused when an `ImpactRow` is built through the analyzer); `needs_confirm` for info-only, warning, conflict plans; `apply_update` unconfirmed with a warning writes nothing, confirmed applies, info-only needs none; review page renders the checkbox only when needed and disables Apply; stage-only change (no rows) applies without confirmation; the existing ADR 0037 warnings (team rename, model rename, dataset rename, task dataset lists) pass through the confirm gate; existing tests that apply plans with warnings are updated to confirm and stay meaningful.
- [ ] Implement; the team/model/dataset/task warnings keep `warning`; date rows that today say `warning` stay `warning` until Task 3 re-grades them.
- [ ] Commit `feat(domain): info/warning/conflict severities and the confirm step`.

### Task 2: The field-rules engine and the Complete lock

**Files:** create `pipes/family/contrib/default/policies/field_rules/__init__.py` and the six per-kind modules (types only in this task); modify `pipes/domain/helpers/entity_update.py`, `pipes/domain/helpers/stage.py`, `pipes/domain/impact.py`; tests `pipes/family/tests/test_field_types.py`, `test_field_rules_engine.py`, `pipes/domain/tests/test_stage.py`.

**Interfaces:**
- Produces: `FieldType` (`'structural' | 'key' | 'non_structural'`); per-kind `TYPES: dict[str, FieldType]` covering every field of the kind's schema (ADR 0038 §2 table; unclassified fields as proposed there).
- Produces: `field_type(kind, field) -> FieldType` (Structural for a field with no entry); `changed_fields(current: dict, proposed: dict) -> set[str]` (union-of-keys, `_` keys stripped).
- Produces: `RULES: dict[str, Callable]` per kind (named exceptions, filled in later tasks; empty here) and `evaluate(entity, stage, current, proposed, ctx) -> list[ImpactRow]` implementing ADR 0038 §3: for each changed field, a kind exception wins, else by type — Non-structural no row; Key `info`/`warning`/`conflict` by stage; Structural `info` (Planning), `warning` (In Progress), `conflict` (Complete). Rows carry `field`, `current_value`, a message naming the field, the type and the stage. `Context` holds `today: date` and lazy accessors for descendants and their stages (`stages_for` once).
- The engine replaces `complete_lock_rows`: `plan_changes` calls `evaluate` for the entity's own change rows; `COMPLETE_EDITABLE` and `complete_lock_rows` are removed; the stage-only change, `_` keys and the task `status` reopen path (exception registered in `field_rules/task.py`: `status` allowed at every stage, `info`) keep working. Kinds without a stage (team, catalog kinds) get no rows.

- [ ] Tests first: `test_field_types.py` fails for any schema field of the six kinds without a type, and compares `UpdateFields.json` with `TYPES` for every field both list (mapping the JSON's entity and label names to schema names in the test, listing the JSON-only fields explicitly as ignored); engine tests per type × stage (the §3 table), omitted key counts as changed, `_` keys ignored, no stage → no rows; Complete: project `title` and task `name` editable, project `name`/`scheduled_end` conflict, task `status` still reopens; the ADR 0037 lock tests are rewritten against the engine (same behaviours, new allowlist); the old allowlist tests that pinned `description`-only are adapted.
- [ ] Implement; remove the old lock code; `plan_changes` keeps its patch semantics (`changed_keys`) and `plan_update` keeps its union-of-keys input.
- [ ] Commit `feat(family): field-rules engine replaces the Complete allowlist`.

### Task 3: The shared date rule

**Files:** modify `pipes/family/common/date_range.py`, the date handling in `ProjectUpdatePolicy`, `ProjectRunUpdatePolicy`, `ModelUpdatePolicy`, `TaskUpdatePolicy`; tests `pipes/family/tests/test_date_range.py`, `test_stage_policies.py`.

**Interfaces:** `date_impacts(entity, stage, current, proposed, ctx) -> list[ImpactRow]` implementing ADR 0038 §5, called from the engine for the structural date fields `scheduled_start`/`scheduled_end` of project, project run, model and task (the engine's Structural row for those fields is replaced by the date rule, not added to it). Descendants and their stages come from `ctx` (one `stages_for` call); an ancestor's date range for the upward rule comes from the entity's ancestors that carry dates.

- [ ] Tests first for each §5 line: end moved earlier (Planning descendant `info`, In Progress `warning`, Complete `conflict`); start moved later (In Progress/Complete descendant started before the new start `conflict`, Planning `info`); extending = one `info` row; upward rule for task and handoff (Planning `info`, In Progress `warning`); Complete entity every date change `conflict`; no per-row queries (`assertNumQueries` independent of descendant count); the old message texts are preserved where a row stays equivalent; the ADR 0037 tests that pinned date warnings are adapted.
- [ ] Implement; delete the per-policy copies.
- [ ] Commit `feat(family): one date rule for project, project run, model and task`.

### Task 4: Project rules

**Files:** `field_rules/project.py`, `ProjectUpdatePolicy.py`; tests `pipes/family/tests/test_field_rules_project.py`.

Implement the ADR 0038 §4 project rows with one test per row and stage: `name` (allowed all stages, `info`; lists the number of entities under the project), `owner` (allowed, `info`), `milestones` (per-milestone comparison by name; Complete: name/description allowed, date change/add/remove `conflict`; In Progress: changing or removing a milestone whose old date is before `ctx.today` `warning`, else `info`; Planning `info` + the other milestones listed), `scenarios` (names compared; added name: Planning `info`, In Progress `warning`, Complete `conflict`; removed or renamed name: same severities, each listing project-run scenarios and model `scenario_mappings` still using the old name), `requirements` (Planning `info`, In Progress `conflict`, Complete `conflict`), `assumptions`/`sensitivities` by type, `title`/`description` no rows.

- [ ] Tests first; implement; commit `feat(family): project update rules`.

### Task 5: Project run rules

**Files:** `field_rules/project_run.py`, `ProjectRunUpdatePolicy.py`; tests `test_field_rules_project_run.py`.

Implement: `name` (every stage, `info`, lists models and tasks of the run), `assumptions` by type (Key), `description` none, `requirements` and `scenarios` Structural by stage (scenario names compared; removed/renamed names list models of the run whose `scenario_mappings`/`expected_scenarios` still use them), dates by the Task 3 rule, `topology` per handoff keyed by `(from_model, to_model)`: `from_model`/`to_model`/dates Structural (stage rows), handoff `description`/`notes` no rows; handoff dates use the upward rule against the run's own range.

- [ ] Tests first; implement; commit `feat(family): project run update rules`.

### Task 6: Model rules

**Files:** `field_rules/model.py`, `ModelUpdatePolicy.py`; tests `test_field_rules_model.py`.

Implement: `name` (every stage; keeps the topology-naming warning of ADR 0037), `modeling_team` (every stage; Planning `info`; In Progress/Complete `warning` listing the model's tasks), `requirements` (Planning `info`; In Progress with model runs `warning` listing model runs, datasets and tasks under the model, nothing flagged; Complete `conflict`), `expected_scenarios`/`scenario_mappings` Structural by stage (Planning `info`, In Progress `warning` listing datasets whose `scenarios` use a removed model scenario name, Complete `conflict`), `assumptions` Key, `display_name`/`type`/`description`/`other` none, dates by the Task 3 rule over the model's tasks.

- [ ] Tests first; implement; commit `feat(family): model update rules`.

### Task 7: Model run rules

**Files:** `field_rules/model_run.py`, `ModelRunUpdatePolicy.py`; tests `test_field_rules_model_run.py`.

Implement: `version`, `config`, `env_deps` `conflict` at every stage (message names "clone the model run"), `source_code` In Progress `warning` / Complete `conflict`, `assumptions` Key by stage, `name` Key by stage, `description`/`notes` none.

- [ ] Tests first (a model run is In Progress from creation; one test proves a new model run's `version` edit conflicts); implement; commit `feat(family): model run update rules`.

### Task 8: Dataset rules

**Files:** `field_rules/dataset.py`, `DatasetUpdatePolicy.py`; tests `test_field_rules_dataset.py`.

Implement: `hash_value` (change with no started dependent task `warning`; a dependent task In Progress or Complete `conflict` naming "create a new dataset version"; Complete dataset `conflict`; the row shows old and new hash), `name` (every stage; keeps the task-list warning of ADR 0037), the other Key fields by type and stage (`version`, `data_format`, `schema_info`, `weather_years`, `model_years`, `units`, `temporal_info`, `spatial_info`, `scenarios`, `sensitivities`, `source_code`), Non-structural fields none. Dependents are the tasks under the dataset through `used`; handoff consumers are not detected (stated in the message docs).

- [ ] Tests first; implement; commit `feat(family): dataset update rules`.

### Task 9: Task rules

**Files:** `field_rules/task.py`, `TaskUpdatePolicy.py`; tests `test_field_rules_task.py`.

Implement: `status` (every stage; leaving `SUCCESS` `warning` listing the task's model run and dataset, else `info`), `assignee` Key by stage, `steps`/`source_code`/`input_parameters`/`output_values` Key by stage, `scheduled_start`/`scheduled_end` by the upward date rule, `completion_date` (Planning/In Progress `info`, Complete `conflict`), `input_datasets`/`output_datasets` (keep the ADR 0037 unknown-dataset `warning`; otherwise Structural by stage), `name`/`description`/`label`/`notes`/`logs` none.

- [ ] Tests first; implement; commit `feat(family): task update rules`.

### Task 10: Display the severities

The pipeline panel's inline editor, its impact-plan sub-panel and the node highlights are removed before Task 1 (see "Notes for the controller"), so the only surface that shows severities is the update page's review step, which the pipeline drawer hosts.

**Files:** `pipes/project/templates/partials/entity-update-body.html`, template tests under `pipes/project/tests/` and `pipes/domain/tests/`.

- [ ] The impact table orders `conflict`, `warning`, `info` and colours them as in Task 1; each row shows its severity label; an info-only plan shows no confirm checkbox; the apply modal text mentions the warnings that were confirmed. View tests for ordering, colours and the checkbox. No `reactflow/src` change and no bundle rebuild.
- [ ] Commit `feat(project): severity badges and ordering in the review table`.

### Task 11: Docs and final verification

- [ ] ADR 0038 (mark every statement against the code; `**Updated:**`), ADR 0037 (the Complete allowlist is superseded: state the engine rule, remove the allowlist text), ADR 0015, ADR 0030 (confirm step, `confirm_warnings`, severities), ADR 0031 (panel severities), ADR 0033-0036 (one short paragraph per kind pointing to its rules), `docs/claude/02-project-structures.md`, `CLAUDE.md` tree (the `field_rules` package, `docs/policies/update/`), `docs/claude/04-adrs-table.md`. Facts only, no change-history wording. Full suites (`pipes.domain pipes.project pipes.family pipes.config`), `manage.py check`, `npm test`, bundles byte-identical to HEAD source. Commit `docs: update policies documented`.

## Notes for the controller

- Pre-task cleanup (its own commits, before Task 1; the user confirmed nothing outside this repository calls the endpoints): the React inline node editor, the panel's impact-plan sub-panel, `impactUrl`/`applyUrl` and node highlights, and the server endpoints `ImpactAnalyzeAPI`, `ImpactApplyAPI` and `PipelineMetadataAPI` are removed. The update form (`EntityUpdateBaseView` and `entity_update.py`) is the only path that validates, plans and applies, so `confirm_warnings` lives in `apply_update` and the review form only.

- The team's `docs/policies/update/` folder is untracked; commit it with the ADR docs in Task 11 (or earlier by the controller), so the field-type test can read `UpdateFields.json` from a checked-in path.
- ADR 0038 §4 rows marked "proposed" in the review summary (project `requirements`, scenario rows, model/dataset `name`, model run `source_code`/`name`, dataset `source_code`/`version`, task `completion_date`, `hash_value` warning) are decisions made by analogy; implementers follow the ADR text.
- After the lock moves into the engine, `plan_changes` keeps patch semantics and only `plan_update` widens to the union of keys.
