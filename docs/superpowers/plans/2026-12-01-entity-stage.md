# Entity Stage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give every project-graph entity a stage (Planning, In Progress, Complete) that the update flow reads: Complete blocks edits outside an allowlist, In Progress runs the kind policies.

**Architecture:** Planning and In Progress are derived from the graph by one helper (`entity_stage`, plus a set-based `stages_for`). Only Complete is stored (`Entity.completed_at`, `completed_by`). `entity_update.py` stays the single enforcement point: the plan adds a Complete-lock `conflict` row and hands the stage to the kind policy. The update form gets a "Mark as Complete" checkbox that travels beside the metadata through the review step.

**Tech Stack:** Django 5, PostgreSQL recursive CTEs (`downstream`/`upstream`), Pydantic v2 schemas, DRF, React/ReactFlow panel (prebuilt bundles).

**Spec:** `docs/ADRs/0037-entity-stage.md` (Accepted). Read ADRs 0015, 0030, 0031 and `docs/claude/02-project-structures.md` ("Entity update") first.

## Global Constraints

- Stage names, exactly: `Planning`, `In Progress`, `Complete` (stored values/keys: `planning`, `in_progress`, `complete`).
- The stage is never in `EntityVersion.metadata`, any schema, form field list, config file or `_`-key. The mark travels as separate POST fields (`mark_complete`, hidden `proposed_stage`) next to `proposed_json`.
- Task has no stored mark: its stage follows `status` (`PENDING` Planning, `RUNNING`/`FAILURE` In Progress, `SUCCESS` Complete); no checkbox on the task form.
- Model run and dataset are never Planning (In Progress until marked Complete).
- Editable when Complete: `description`, `display_name`, `notes` (where the schema has them), plus `status` for a task. A submit that changes only the stage is always allowed.
- Marking Complete lists every descendant still In Progress as a `warning` row; nothing cascades.
- Editor (level 3, `user_can_update`) marks/reopens. Nothing here changes permission levels.
- Helpers live in `pipes/domain/helpers/`; one view class per file; confirmations are centered modals; square corners; no change-history wording in docs; no catalog imports in project/domain code.
- Migration is data-preserving (nullable columns, nothing marked).
- Bundles: rebuild only in the last task of a phase (`docker compose exec webpack npm run build`, restore `static/bundles/reactflow.js`, commit only `projectPipeline.js` and `projectRunPipeline.js`; the dev watcher rewrites bundles, never `git add` them elsewhere).
- Tests: `docker compose exec -e POSTGRES_DB=<unique> app python manage.py test <paths> --settings pipes.settings.local --noinput`; JS `docker compose exec webpack npm test`. Known unrelated failure: `test_overview_admin_gets_descendants_by_kind`.

## Review Focus

- A task whose `status` is `SUCCESS` must be locked exactly like a Complete entity, and reopening it (changing `status`) must stay possible while locked.
- Marking Complete and editing fields in one submit: the lock is evaluated against the stage BEFORE the submit, so a Complete entity cannot be reopened and edited in one apply (two applies).
- The pipeline drawer, `ImpactApplyAPI` and `PipelineMetadataAPI` must not be a way around the lock.
- List pages must not issue one stage query per row (`stages_for`).
- A stale form: the fingerprint must also cover the stored mark, so two users cannot both mark/reopen from the same page state.

## File Structure

- Create `pipes/domain/helpers/stage.py` — `Stage` constants, `entity_stage(entity)`, `stages_for(entities)`, `COMPLETE_EDITABLE`, `complete_lock_rows(entity, changes)`, `in_progress_descendants(entity)`, `set_complete(entity, user)`, `reopen(entity)`.
- Create `pipes/domain/migrations/0003_entity_stage_mark.py`.
- Modify `pipes/domain/models.py` (`Entity.completed_at`, `completed_by`), `pipes/domain/impact.py` (stage handed to the policy), `pipes/domain/helpers/entity_update.py` (lock in the plan, `apply_update(..., stage_change=)`, fingerprint), `pipes/domain/views/EntityUpdateBaseView.py` (checkbox read/carry), `pipes/domain/apis/EntityFieldsAPI.py` (`stage`), `pipes/project/apis/PipelineMetadataAPI.py` (refuse Complete), templates `entity-update-body.html`, the six detail pages, `AttributePanel.jsx`/`panelLogic.js`.
- Policies in `pipes/family/contrib/default/policies/`.
- Tests: `pipes/domain/tests/test_stage.py` plus per-area additions.

---

### Task 1: Stored mark and `entity_stage`

**Files:** Create `pipes/domain/helpers/stage.py`, `pipes/domain/migrations/0003_entity_stage_mark.py`, `pipes/domain/tests/test_stage.py`; modify `pipes/domain/models.py`.

**Interfaces:**
- Produces: `Entity.completed_at: DateTimeField(null=True, blank=True)`, `Entity.completed_by: FK(User, null=True, SET_NULL, related_name='+')`.
- Produces: `PLANNING = 'planning'`, `IN_PROGRESS = 'in_progress'`, `COMPLETE = 'complete'`; `STAGE_LABELS = {'planning': 'Planning', 'in_progress': 'In Progress', 'complete': 'Complete'}`.
- Produces: `entity_stage(entity) -> str` and `stages_for(entities: Iterable[Entity]) -> dict[int, str]` (same results as `entity_stage`, query count independent of the number of entities: a fixed number of queries per kind present).
- Produces: `in_progress_descendants(entity) -> list[Entity]` (descendants whose stage is `in_progress`).

- [ ] Write tests first (`test_stage.py`): every row of the ADR 0037 §2 derivation table (project/run/model with and without children; model run and dataset never planning; task by status incl. `FAILURE`; marked Complete wins for every kind except task whose stage follows `status`); `stages_for` equals `entity_stage` for a mixed list and uses a bounded number of queries (`assertNumQueries` with 1 and with 10 models); migration check: existing rows have null `completed_at`.
- [ ] Add the two columns and the migration (data-preserving, nullable).
- [ ] Implement `entity_stage`: derive from the kind via direct relationship labels (`runs`, `requires`, `performs`, `produced`, `used`) and the children's stages; project run is In Progress when any of its models is In Progress/Complete; project when any of its runs is. A model is In Progress when it has a `performs` edge.
- [ ] Implement `stages_for` with set-based queries (one relationship query per kind present); `entity_stage(e)` may call it.
- [ ] Run the tests; commit `feat(domain): entity stage derivation and the stored Complete mark`.

### Task 2: The Complete lock and the stage in the plan

**Files:** Modify `pipes/domain/helpers/stage.py`, `pipes/domain/impact.py`, `pipes/domain/helpers/entity_update.py`, `pipes/project/apis/PipelineMetadataAPI.py`; tests in `pipes/domain/tests/test_stage.py`, `test_entity_update.py`, `pipes/project/tests/` (apply API).

**Interfaces:**
- Produces: `COMPLETE_EDITABLE: dict[str, frozenset[str]]` (per kind: `description`, `display_name`, `notes` where the schema has them; task adds `status`).
- Produces: `complete_lock_rows(entity, changes: dict) -> list[ImpactRow]` — empty unless `entity_stage(entity) == 'complete'`; one `conflict` row per changed field not in the allowlist: `"<field> cannot change while the <kind label> is Complete. Reopen it first."` (`direction='upstream'`, `entity_id` the entity's).
- Produces: `ImpactAnalyzer(entity, proposed, stage=None)`; the analyzer sets `policy.stage = stage` (default `entity_stage(entity)`) before calling the kind policy, and `BaseUpdatePolicy` gains `stage: str = 'planning'`.
- `plan_changes` appends the lock rows and sets `can_apply = False` when any row is a conflict.

- [ ] Tests first: a Complete model with a changed `scheduled_end` gives a conflict and `can_apply` false; a changed `description` does not; a task `SUCCESS` with changed `input_datasets` conflicts, with only `status` changed does not; `apply_update` on a Complete entity returns `reason='conflict'` and writes nothing; `ImpactApplyAPI` returns the conflict; `PipelineMetadataAPI` answers 409 for a Complete entity and still saves for others; a stage-only change (no metadata change) is allowed.
- [ ] Implement the allowlist and `complete_lock_rows`, wire into `plan_changes` and the analyzer; keep `plan_update`/`apply_update` the only callers.
- [ ] Run `pipes.domain pipes.project pipes.family`; commit `feat(domain): Complete blocks edits outside the allowlist`.

### Task 3: Mark Complete and reopen from the update form

**Files:** Modify `pipes/domain/views/EntityUpdateBaseView.py`, `pipes/domain/helpers/entity_update.py`, `pipes/domain/helpers/stage.py`, `pipes/project/templates/partials/entity-update-body.html`; tests in `pipes/domain/tests/test_stage.py` and the per-kind update view tests (one representative kind plus task).

**Interfaces:**
- Produces: `set_complete(entity, user)` / `reopen(entity)` (set or clear `completed_at`/`completed_by`; raise `ValueError` for a kind with no stored mark, i.e. task).
- Produces: `apply_update(entity, proposed, user=None, *, complete: bool | None = None)` — `None` leaves the mark alone; `True`/`False` marks/reopens inside the same transaction after the metadata is saved; a no-op mark is not an error.
- Produces: `stage_change_rows(entity, complete: bool | None) -> list[dict]` for the Changes table (`{'field': 'Stage', 'from': 'In Progress', 'to': 'Complete'}`) and warning `ImpactRow`s from `in_progress_descendants` when marking Complete.
- The fingerprint includes the stored mark; the form carries `mark_complete` (checkbox, edit page) and hidden `proposed_stage` (`complete`/`open`, review page). Task forms render no checkbox.

- [ ] Tests first: checkbox checked → review shows a Stage row and descendant warnings, apply sets `completed_at`/`completed_by` and the entity is Complete; unchecked on a Complete entity → reopen; stage-only change reviews as a change (not "No changes to apply."); marking Complete together with a field change on a Planning entity works; on a Complete entity a field change and a reopen in the same submit is refused (lock) — reopen alone works; stale fingerprint after another user marked it; Viewer/Contributor cannot; task shows no checkbox and posting `mark_complete` for a task is ignored; embed mode carries the fields.
- [ ] Implement in the base view (read the checkbox on review, carry `proposed_stage` through review/back/apply, pass `complete=` to `apply_update`), template checkbox ("Mark as Complete", checked when the stored mark exists; help text states what Complete blocks), review row, modal text.
- [ ] Run tests; commit `feat(domain): mark an entity Complete or reopen it from the update form`.

### Task 4: Display the stage

**Files:** Modify `pipes/domain/apis/EntityFieldsAPI.py`, the six detail templates (`project-overview.html`, `project-run-detail.html`, `project-model-detail.html`, `project-model-run-detail.html`, `project-dataset-detail.html`, `project-task-detail.html`) and their views (`stage` + `stage_label` context via `entity_stage`), list views (`stages_for`), `reactflow/src/common/AttributePanel.jsx`, `panelLogic.js`, tests.

**Interfaces:**
- `EntityFieldsAPI` returns `stage` (`planning|in_progress|complete`) and `stage_label`.
- A template partial `partials/entity-stage-badge.html` (`stage`, `stage_label`): Planning grey, In Progress blue (`#0079C2`), Complete green; rounded badge style (badges are the allowed exception to square corners).
- The panel shows the same badge beside the node name (`stageBadge(stage)` pure helper in `panelLogic.js`, node-tested).

- [ ] Tests first: API returns the stage for each state; each detail page shows the badge text; the model, run and dataset lists issue a bounded number of queries (`assertNumQueries` comparing 2 vs 10 rows); JS tests for `stageBadge` and the panel rendering.
- [ ] Implement; last step of the task: rebuild and commit bundles.
- [ ] Commits: `feat(project): stage badge on the detail pages and lists`, `feat(reactflow): stage badge in the node panel`, `build: rebuild pipeline viewer bundles`.

### Task 5: In Progress policies

**Files:** Modify the policies under `pipes/family/contrib/default/policies/`; tests in `pipes/family/tests/` (policy tests).

Policies read `self.stage`; they return nothing when the stage is `planning`. All rows are `warning`s (the only `conflict` is the Complete lock), and each fires only when the relevant field actually changed against the entity's current metadata (this also ends the repeat-on-every-edit noise of the date rules).

- [ ] Share one helper `pipes/family/common/date_range.py` (`date_text(value)`, `range_impacts(entity, proposed, child|parent, direction)`) used by `ProjectUpdatePolicy`, `ProjectRunUpdatePolicy`, `ModelUpdatePolicy`; fire only when `scheduled_start`/`scheduled_end` changed.
- [ ] `ModelUpdatePolicy`: renaming a model (`name` changed) warns each project run whose `topology` names the old model (`from_model`/`to_model`); changing `scheduled_start`/`scheduled_end` is compared with the model's tasks' dates through the existing child rule.
- [ ] `DatasetUpdatePolicy`: renaming a dataset warns each task that lists the old name in `input_datasets` or `output_datasets`.
- [ ] `TaskUpdatePolicy`: changing `input_datasets`/`output_datasets` warns for each listed name that is not a dataset name under the same model run.
- [ ] `ModelRunUpdatePolicy`: left empty (a model run has no dates or names other entities refer to); say so in a comment.
- [ ] Tests per rule: fires only In Progress, only when the field changed, never in Planning, message text; commit `feat(family): stage-aware update policies for model, dataset and task` and `refactor(family): one shared date-range impact helper`.

### Task 6: Docs and final verification

- [ ] ADR 0037: confirm statements against the code, `**Updated:**` date; ADR 0015 (policies get the stage), 0030 (form checkbox, the mark in the review step, lock), 0031 (descriptor `stage`, panel badge), 0033-0036 (badge and the Complete lock per kind), `docs/claude/02-project-structures.md`, `03-architecture.md`, `04-adrs-table.md`, `CLAUDE.md` tree (new files). Facts, no change-history wording.
- [ ] Full suite `pipes.domain pipes.project pipes.family pipes.config`, `manage.py check`, `npm test`; bundles byte-identical to HEAD source; commit `docs: entity stage documented`.

## Notes for the controller

- Config intake only creates entities (no update path), so it cannot bypass the lock; `PipelineMetadataAPI` is handled in Task 2.
- A model run has no dates in its schema, so a model's dates cannot be compared with model run dates; Task 5 compares with children that do have dates (tasks) only.
- Per-kind lock allowlists are data in `COMPLETE_EDITABLE` and can be changed without code changes elsewhere.
