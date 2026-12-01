# ADR 0037 — Entity Stage: Planning, In Progress, Complete

**Date:** 2026-12-01
**Updated:** 2026-12-01
**Status:** Accepted

---

## Context

An entity of the project graph (ADR 0007: project, project run, model, model run, dataset, task) carries no state that
says how far along it is. The update flow (ADR 0015, ADR 0030) therefore treats every edit alike: validators check the
proposed metadata on its own, and the per-kind update policies compare dates with parents and children. Only `task` has
a state, its `status` metadata field (`PENDING`, `RUNNING`, `SUCCESS`, `FAILURE`). Catalog items have a curation status
(ADR 0029), which is a separate concept stored on `CatalogItem`.

Each entity belongs to one project. Config intake creates new entities for every project, run and model it ingests (a
model is keyed by run name and model name), and the create flow adds one entity under one parent, so the same model in
two projects is two entities. The graph tables do not enforce this: `owning_projects(entity)` returns a list, and a link
added by hand could give an entity a second project. A stage belongs to the entity, so a shared entity has one stage for
every project that owns it.

What may change safely depends on how far an entity has progressed. A model that has no model run can change any
attribute. A model that has model runs cannot move its dates away from the dates those runs executed in without
consequence. A model that is finished should not change by accident.

---

## Decision

Every entity of the project graph has a **stage**: `Planning`, `In Progress` or `Complete`. The update flow reads the stage
to decide what an edit may do.

### 1. Planning and In Progress are derived; only Complete is stored

The stage is computed from the graph whenever it is needed, by one function in `pipes/domain/helpers/` (`entity_stage`).
Nothing writes Planning or In Progress, so they cannot disagree with the graph, whichever path created or deleted a
relationship (config intake, delete views, pipeline save, cascades).

Complete is a decision of a person and cannot be derived, so it is stored on `Entity` as `completed_at` (nullable
datetime) and `completed_by` (nullable user); `completed_at` null means the entity is not marked Complete. Existing rows
get null, so the migration is data-preserving and marks nothing.

Because an entity belongs to one project, the stage is the stage of that project's copy: marking a model Complete in
project A does not affect the model of project B.

The stage is not part of `EntityVersion.metadata`, so it is not in any schema, form field, config file or pipeline panel
field list.

### 2. Derivation

| Kind | Complete | In Progress | Planning |
|---|---|---|---|
| project | marked | one of its project runs is In Progress or Complete | otherwise |
| project run | marked | one of its models is In Progress or Complete | otherwise |
| model | marked | it has a model run | otherwise |
| model run | marked | not marked | never (a model run records a run that happened) |
| dataset | marked | not marked | never (a dataset records produced data) |
| task | `status` is `SUCCESS` | `status` is `RUNNING` or `FAILURE` | `status` is `PENDING` |

A task has no stored mark: its stage follows its `status`, and reopening a task means changing its `status`. A dataset
and a model run have no Planning stage; they are In Progress until marked Complete.

A graph being built is not progress: attaching a child entity does not move a parent out of Planning. Execution evidence
does (a model run exists, a task runs).

### 3. Marking Complete and reopening

An Editor (level 3, `user_can_update`) marks an entity Complete or reopens it from the update form, which carries a Stage
control beside the metadata fields. The change goes through the review step like any edit: the Changes table shows the
stage change and the Impacts table lists each descendant that is still In Progress when the entity is marked Complete
(warnings only). Nothing cascades: marking a parent Complete never marks a child, and a child edited later does not
reopen its parent.

### 4. The stage in the update flow

`pipes/domain/helpers/entity_update.py` is the only enforcement point, so the update form, `ImpactApplyAPI` and the
pipeline drawer behave alike. The analyzer passes the stage to the kind's policy (`ImpactAnalyzer` computes it once).

- **Planning:** no stage-based impact rows. Edits apply freely.
- **In Progress:** the kind policies compare changed fields with the facts below the entity (for example a model's
  `scheduled_start` and `scheduled_end` against the dates of its model runs). A row is a `warning` unless the policy
  states a `conflict`.
- **Complete:** every change to a field outside the kind's *editable-when-complete* list returns a `conflict` row
  ("<field> cannot change while the <kind> is Complete. Reopen it first."), so `can_apply` is false. The list is
  `description`, `display_name`, `notes` where the schema has them, plus `status` for a task (the reopen path). A submit
  that changes only the stage is always allowed. The stage is evaluated before the submit's own stage change, so
  reopening and editing other fields are two applies.

This is the first use of `conflict` by a policy.

### 5. Display

The detail page of each kind and the pipeline panel show the stage as a badge (Planning grey, In Progress blue,
Complete green), from the same function. The project and run lists may show it too.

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
- Policies gain a stage input. `DatasetUpdatePolicy`, `ModelRunUpdatePolicy` and `TaskUpdatePolicy` stop being empty
  where they get rules; the date policies that warn on every edit (ADR 0015) are refined to fire only when a date
  changed.
- Config intake that updates an existing entity and `PipelineMetadataAPI` (unvalidated, unused by the UI) must not bypass
  the Complete lock. Whether they go through `apply_update` is decided in the implementation plan.
- `entity_stage` queries the graph; list pages need a set-based variant (one query per kind) so a list does not issue a
  query per row.

## Settled details

1. Storage is `Entity.completed_at` and `Entity.completed_by`, not a single stage column, so the mark records who and when.
2. A task with `status` `FAILURE` is In Progress: it has run and may be run again.
3. The editable-when-complete list is `description`, `display_name` and `notes` for the kinds whose schema has them, plus
   `status` for a task.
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
