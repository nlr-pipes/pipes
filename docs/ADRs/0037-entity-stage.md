# ADR 0037 — Entity Stage: Planning, In Progress, Complete

**Date:** 2026-12-01
**Updated:** 2026-12-01
**Status:** Accepted

---

## Context

An entity of the project graph (ADR 0007: project, project run, model, model run, dataset, task) carries a stage that
says how far along it is. Without one, the update flow (ADR 0015, ADR 0030) would treat every edit alike: validators
check the proposed metadata on its own, and the per-kind update policies compare dates with parents and children. Only
`task` has a state of its own, its `status` metadata field (`PENDING`, `RUNNING`, `SUCCESS`, `FAILURE`). Catalog items
have a curation status (ADR 0029), which is a separate concept stored on `CatalogItem`.

Each entity belongs to one project. Config intake creates new entities for every project, run and model it ingests (a
model is keyed by run name and model name), and the create flow adds one entity under one parent, so the same model in
two projects is two entities. The graph tables do not enforce this: `owning_projects(entity)` returns a list, and a link
added by hand could give an entity a second project. A stage belongs to the entity, so a shared entity has one stage for
every project that owns it.

What may change safely depends on how far an entity has progressed. A model that has no model run can change any
attribute. A model whose tasks carry dates cannot move its own dates away from them without consequence. A model that is
finished should not change by accident.

---

## Decision

Every entity of the project graph has a **stage**: `Planning`, `In Progress` or `Complete`. The update flow reads the stage
to decide what an edit may do. A kind outside the project graph (`team`, the `catalog_*` kinds) has no stage:
`entity_stage` returns `None` for it and the stage-aware rules never apply to it.

### 1. Planning and In Progress are derived; only Complete is stored

The stage is computed from the graph whenever it is needed, by `pipes/domain/helpers/stage.py`:

- `entity_stage(entity)` returns `planning`, `in_progress`, `complete` or `None`.
- `stages_for(entities)` returns the stage of many entities at once, keyed by pk, with a query count that depends on the
  kinds present and not on the number of entities. Lists use it.
- `stage_context(entity)` and `stage_contexts(entities)` return `stage` and `stage_label` for templates and the
  descriptor API (both `None` when the entity has no stage).
- `STAGE_LABELS` maps the three values to "Planning", "In Progress" and "Complete".

Nothing writes Planning or In Progress, so they cannot disagree with the graph, whichever path created or deleted a
relationship (config intake, delete views, pipeline save, cascades).

Complete is a decision of a person and cannot be derived, so it is stored on `Entity` as `completed_at` (nullable
datetime) and `completed_by` (nullable user, `SET_NULL`); `completed_at` null means the entity is not marked Complete.
Migration `pipes/domain/migrations/0002_updated_fields_catalog_authors.py` adds both columns and leaves every existing row null, so it
is data-preserving and marks nothing. `set_complete(entity, user)` keeps the first mark when an entity is already marked;
`reopen(entity)` clears both columns. Both raise `ValueError` for a task.

Because an entity belongs to one project, the stage is the stage of that project's copy: marking a model Complete in
project A does not affect the model of project B.

The stage is not part of `EntityVersion.metadata`, so it is not in any schema, form field, config file or pipeline panel
field list.

### 2. Derivation

| Kind | Complete | In Progress | Planning |
|---|---|---|---|
| project | marked | one of its project runs (`runs` edge) is In Progress or Complete | otherwise |
| project run | marked | one of its models (`requires` edge) is In Progress or Complete | otherwise |
| model | marked | it has a model run (`performs` edge) | otherwise |
| model run | marked | not marked | never (a model run records a run that happened) |
| dataset | marked | not marked | never (a dataset records produced data) |
| task | `status` is `SUCCESS` | `status` is `RUNNING` or `FAILURE` | `status` is `PENDING`, missing or unknown |

A task has no stored mark: its stage follows the `status` of its current version (compared trimmed and upper-cased), and
reopening a task means changing its `status`. A dataset and a model run have no Planning stage; they are In Progress until
marked Complete.

A graph being built is not progress: attaching a child entity does not move a parent out of Planning. Execution evidence
does (a model run exists, a task runs).

### 3. Marking Complete and reopening

An Editor (level 3, `user_can_update`) marks an entity Complete or reopens it from the update form, which carries a
Stage fieldset beside the metadata fields. The fieldset shows the current stage and a "Mark as Complete" checkbox
(`mark_complete`), and a help line that names the fields that stay editable while Complete. The kinds that have it are
project, project run, model, model run and dataset (`has_stored_mark`); a task has no checkbox and every stage input
posted for a task is ignored.

The change goes through the review step like any edit. The review carries the choice as a hidden `proposed_stage` input
(`complete` or `open`) beside `proposed_json`, never inside the metadata. Review shows:

- a `Stage` row in the Changes table (`{'field': 'Stage', 'from': <label>, 'to': <label>}`; the target of a reopen is the
  stage the entity then derives), which also counts as a change, so a stage-only submit reaches the review;
- one `warning` row in the Impacts table for each descendant that is In Progress when the entity is marked Complete. The
  descendants are the hierarchy descendants only (edges `runs`, `requires`, `performs`, `produced`, `used`; `handoff`,
  `affiliated` and `_contains` edges are not followed). The row says the descendant is unchanged by the mark.

The confirm modal counts only the changed metadata fields (the Stage row is not one) and states "The <kind> will be marked
Complete." or "The <kind> will be reopened." when the mark changes alongside them. A submit that changes only the mark
asks "Mark <name> as Complete?" or "Reopen <name>?" instead.

Nothing cascades: marking a parent Complete never marks a child, and a child edited later does not reopen its parent.

`apply_update(entity, proposed, user, complete=None)` takes `complete` (`True` marks, `False` reopens, `None` leaves the
mark alone). The mark is set or cleared in the same transaction, after the metadata is saved and the post-apply hook has
run, so a refused apply or a hook error leaves the mark unchanged. `plan_update(entity, proposed, complete=None)` adds the
Stage row and the warning rows. `ImpactApplyAPI` calls `apply_update` without `complete`, so the pipeline API never
changes the mark.

The update form's stale-form check uses `form_fingerprint(entity)`: the plain metadata fingerprint when the entity is not
marked Complete (and for every task), and a fingerprint that includes the mark when it is marked. A page rendered before
another user marked or reopened the entity carries a different fingerprint and is refused ("This <kind> changed since you
opened it. Reload and try again.").

### 4. The stage in the update flow

`pipes/domain/helpers/entity_update.py` is the only enforcement point, so the update form, `ImpactApplyAPI` and the
pipeline drawer behave alike. `plan_changes` reads the stage once (`entity_stage`, `Planning` for a kind with none), hands
it to `ImpactAnalyzer(entity, changes, stage=...)`, and the analyzer sets it on the kind's policy (`policy.stage`).

- **Planning:** no stage-based policy rows. Edits apply freely.
- **In Progress:** the kind policies run their rules. Each rule fires only when the field it watches changed and only
  while the changed entity is In Progress, so a project or project run that has no model run (and is therefore Planning)
  shows no date warnings. A row is a `warning`. The rules:
  - project: `scheduled_start`/`scheduled_end` against the dates of the descendants that carry dates;
  - project run: its dates against the parent project's dates and against its descendants' dates;
  - model: its dates against the descendants that carry dates (tasks; a model run has no dates) and against its
    ancestors' dates, and a rename warns the project run whose `topology` names the old model;
  - model run: no rule;
  - dataset: a rename warns each task of the same model run that lists the old name in `input_datasets` or
    `output_datasets` (one row per task per model-run ancestor; tasks of other model runs are not covered);
  - task: each dataset name newly listed in `input_datasets` or `output_datasets` that is not a dataset produced by the
    task's model run warns.

  The date comparison is shared by the three date policies in `pipes/family/common/date_range.py`.
- **Complete:** every changed field outside the kind's *editable-when-complete* list (`COMPLETE_EDITABLE` in
  `stage.py`) returns a `conflict` row ("<field> cannot change while the <kind> is Complete. Reopen it first."), so
  `can_apply` is false and the Apply button is disabled. The list per kind:

  | Kind | Editable while Complete |
  |---|---|
  | project, project run | `description` |
  | model, dataset | `description`, `display_name` |
  | model run | `description`, `notes` |
  | task | `description`, `notes`, `status` |

  A submit that changes only the stage is allowed. The lock reads the stored stage before the submit's own stage change,
  so reopening an entity and editing its locked fields is two applies. The lock input is the union of the keys of the
  stored and the proposed metadata (`lock_changes`): a stored key that the proposal omits is dropped by `apply_update`
  and so counts as a change.

The `conflict` rows come from the Complete lock in `plan_changes` (`complete_lock_rows`), not from a policy.

`ImpactAnalyzeAPI` calls `plan_changes` with `proposed_changes` as a patch: an omitted key means unchanged, and a key
whose value equals the stored one is not a change (it gives no lock row), so its preview can differ from
`ImpactApplyAPI`, which receives the full metadata and treats an omitted key as removed. A review derives the entity's
stage once and hands it to the impact analysis, the stage rows and the lock.
`PipelineMetadataAPI` answers 409 for a Complete entity without saving.

### 5. Display

The stage is shown as a badge (`partials/entity-stage-badge.html`) in the title of the project overview, the project run
page and the model, model run, dataset and task detail pages, and as a Stage column in the project, project run, model,
dataset and task lists (each list calls `stage_contexts` once per page). Colours come from
`.entity-stage-badge[data-stage]` in `pipes/home/static/css/base.css`: Planning grey `#626D72`, In Progress blue
`#0079C2`, Complete green `#7DA544`.

`EntityFieldsAPI` returns `stage` and `stage_label` beside `can_edit` (ADR 0031). The pipeline panel header shows them as
a badge (`StageBadge.jsx`, `stageBadge` in `panelLogic.js`). The project run page header badge is read again from
`EntityFieldsAPI` on every `pipes:entity-updated` event, because a model's update can change the run's stage.

### 6. Known limits

- Config intake can still add children under a Complete entity; it only creates entities and never updates one.
- Two concurrent marks of the same entity may record either user and time (`set_complete` does not lock the row).
- After an applied update, the panel badge of an ancestor node (whose stage the update changed) refreshes when that node is
  selected again.

---

## Alternatives Considered

- **Store all three values and keep them in sync.** Every writer of relationships and of task status must update the
  column; one missed path leaves the label disagreeing with the graph. A single writer module would be needed, as for the
  catalog lifecycle (ADR 0029). Rejected: derivation is always right.
- **Put the stage in the metadata.** It would appear in the schema, form, config files and panel, and a config upload
  could set it silently. Rejected.
- **Stage on `EntityVersion` or on the kind.** An entity has one in-place-edited current version (ADR 0030), so a version
  stage copies the entity's. A kind is a type, not a state. Rejected.
- **In Progress when any child is attached.** Config intake builds the whole graph in one upload, so every project would
  start In Progress. Rejected for execution evidence.
- **Complete warns instead of blocking.** It would have no effect on what can be edited. Rejected.
- **Automatic Complete** when every child is Complete. Several kinds are Complete with no child (a dataset with no
  tasks), and a person may not consider it done. Rejected for an explicit mark.

---

## Consequences

- One migration on `Entity` (`completed_at`, `completed_by`), data-preserving.
- Policies carry a `stage` input (`BaseUpdatePolicy.stage`, `in_progress`). `DatasetUpdatePolicy` and `TaskUpdatePolicy`
  carry rules; `ModelRunUpdatePolicy` has none. The date rules fire only when a date changed.
- `entity_stage` queries the graph; `stages_for` is the set-based variant for lists, so a list does not issue a query
  per row.

## Settled details

1. Storage is `Entity.completed_at` and `Entity.completed_by`, not a single stage column, so the mark records who and when.
2. A task with `status` `FAILURE` is In Progress: it has run and may be run again.
3. The editable-when-complete list is `description` for project and project run, `description` and `display_name` for
   model and dataset, `description` and `notes` for model run, and `description`, `notes` and `status` for task.
4. The Stage control is a "Mark as Complete" checkbox on the update form (project, project run, model, model run and
   dataset). A task has no checkbox: its stage follows its `status` field. The stage change travels beside the metadata in
   the review step, never inside it.

---

## Related

- ADR 0004 — Domain entity graph
- ADR 0007 — Default family kinds and hierarchy
- ADR 0015 — Entity attribute update with impact plan
- ADR 0029 — Catalog item status (a separate concept)
- ADR 0030 — Entity update flow
- ADR 0031 — Pipeline panel and embedded update
- ADR 0033, 0034, 0035, 0036 — Model, model run, dataset and task pages
