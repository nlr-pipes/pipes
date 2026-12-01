# ADR 0015 — Entity Attribute Update with Impact Plan

**Date:** 2026-07-07
**Updated:** 2026-07-07, 2026-11-06, 2026-11-30, 2026-12-01
**Status:** Accepted

---

## Context

An entity's `EntityVersion.metadata` can be changed after intake. A change can silently invalidate related entities:
changing a project's `scheduled_end` to an earlier date can put downstream project runs and model runs out of range.
A blind overwrite corrupts the constraint integrity of the entity graph.

The solution must:

1. Let users edit any metadata field (flat and nested) of an entity through its update page (ADR 0030)
2. Before writing to the DB, walk the **full** upstream and downstream DAG to identify all
   entities whose attributes conflict with or are warned by the proposed change
3. Present an impact plan for the user to review on the review step of the update page — surfacing only entities with
   something to say (`warning` or `conflict`)
4. Apply the change to `EntityVersion.metadata` in place only when the user confirms and
   there are no blocking conflicts

Decisions:
- **UX:** the server-rendered update page of ADR 0030 (edit, review, apply); the pipeline panel opens it in a drawer (ADR 0031)
- **Scope:** one entity at a time
- **Versioning:** mutate `EntityVersion.metadata` in place (versioning ADR is future work)
- **Impact depth:** full upstream + downstream DAG walk
- **Impact display:** only `warning` and `conflict` rows surfaced; unaffected entities omitted
- **Conflict severity:** all policy rows are `warning`; `conflict` comes from the Complete lock of ADR 0037, added by
  `plan_changes` in `pipes/domain/helpers/entity_update.py`, not by a policy
- **Directional rule:** shrinking a date window flags children; expanding never does
- **Policy location:** `pipes/family/contrib/<family>/policies/` — mirrors validator structure

---

## Decision

### 1. Where the plan is shown

The impact plan appears on the review step of the update page (`entity-update.html`, `partials/entity-update-body.html`,
ADR 0030 §4): a table of the changed fields, then one row per affected entity (name, kind, field, current value,
`warning` amber or `conflict` red, message). Apply is disabled and a notice is shown while any row is a `conflict`.
The pipeline panel (ADR 0031) shows no plan itself: its Edit button opens the same page in a drawer, so the plan appears
there. No other surface plans or applies a change.

---

### 2. Ignored UI keys

A top-level key that starts with `_` (`_entity_pk`, `_kind_label`) is UI-only for every kind: `strip_ui_keys` in
`pipes/domain/helpers/entity_update.py` removes such keys from the proposed metadata in `apply_update`, `plan_update` and
`plan_changes`, so the update form never compares, plans, validates or stores them.

---

### 3. Layer Architecture

```
pipes/domain/impact.py
    FieldUpdatePolicy      Protocol (interface only — no family logic)
    ImpactAnalyzer         walks DAG, dispatches to policies, collects ImpactRows
    ImpactRow              dataclass
    ImpactPlan             dataclass

pipes/family/common/policies.py
    BaseUpdatePolicy       concrete base — default no-op implementations; `stage`, `in_progress`, `current_metadata`

pipes/family/common/date_range.py
    range_impacts          shared scheduled-date comparison for the project, project run and model policies

pipes/family/contrib/default/policies/
    __init__.py
    DefaultUpdatePolicy.py     orchestrator: maps kind → policy class
    ProjectUpdatePolicy.py
    ProjectRunUpdatePolicy.py
    ModelUpdatePolicy.py
    ModelRunUpdatePolicy.py
    DatasetUpdatePolicy.py
    TaskUpdatePolicy.py

pipes/family/utils.py
    get_update_policy_class(family)    new helper, same pattern as get_validator_class()
```

**Dependency direction:**
- `domain` defines `FieldUpdatePolicy` Protocol — no family imports in `domain`
- `family/common` implements `BaseUpdatePolicy` — imports `ImpactRow` from `domain`
- `family/contrib/default/policies/` implements per-kind logic — imports from `family/common`
- `ImpactAnalyzer` calls `get_update_policy_class()` at runtime — no hardcoded family imports

This mirrors the existing validator layer exactly (`BaseValidator` in `family/common`,
per-kind validators in `family/contrib/default/validators/`, `DefaultValidator` as orchestrator).

---

### 4. `FieldUpdatePolicy` Protocol

```python
# pipes/domain/impact.py

class FieldUpdatePolicy(Protocol):
    def check_as_upstream(
        self,
        entity: Entity,
        proposed: dict,
        child: Entity,
        child_metadata: dict,
    ) -> list[ImpactRow]:
        """
        Called when `entity` is being changed and `child` is a downstream entity.
        Return rows only for warnings or conflicts. Empty list = child unaffected.
        """
        ...

    def check_as_downstream(
        self,
        entity: Entity,
        entity_metadata: dict,
        parent: Entity,
        proposed: dict,
    ) -> list[ImpactRow]:
        """
        Called when `parent` is being changed and `entity` is an upstream entity.
        Return rows only for warnings or conflicts. Empty list = entity unaffected.
        """
        ...
```

`BaseUpdatePolicy` in `pipes/family/common/policies.py` implements both methods as no-ops
returning `[]`. It also carries the changed entity's `stage` (`planning`, `in_progress` or `complete`, ADR 0037), which
`ImpactAnalyzer` sets on the policy before calling it; `in_progress` is true only in the In Progress stage. A policy rule
fires only when the field it watches changed and only while the entity is In Progress, so an entity in Planning gets no
stage-based rows. Per-kind policies override only the methods relevant to their kind:
- Leaf nodes (e.g. `TaskUpdatePolicy`) only need `check_as_downstream`
- Root nodes (e.g. `ProjectUpdatePolicy` in default family) only need `check_as_upstream`

---

### 5. `DefaultUpdatePolicy` Orchestrator

```python
# pipes/family/contrib/default/policies/DefaultUpdatePolicy.py

KIND_POLICY_MAP = {
    'project':     ProjectUpdatePolicy,
    'project_run': ProjectRunUpdatePolicy,
    'model':       ModelUpdatePolicy,
    'model_run':   ModelRunUpdatePolicy,
    'dataset':     DatasetUpdatePolicy,
    'task':        TaskUpdatePolicy,
}

class DefaultUpdatePolicy:
    def get_policy_for_kind(self, kind: str) -> BaseUpdatePolicy:
        cls = KIND_POLICY_MAP.get(kind)
        return cls() if cls else BaseUpdatePolicy()
```

`get_update_policy_class('default')` returns `DefaultUpdatePolicy`. Adding a new kind
requires only a new policy file and one entry in `KIND_POLICY_MAP`. Adding a new family
requires a new `<Family>UpdatePolicy` orchestrator registered in `pipes/family/utils.py`. A family without its own
`policies` module (IFAC) uses `DefaultUpdatePolicy`, because it inherits the Default family's kinds and validators;
an import error other than a missing `policies` module raises.

---

### 6. `ImpactAnalyzer`

```python
# pipes/domain/impact.py

class ImpactAnalyzer:
    def __init__(self, entity: Entity, proposed_changes: dict, stage: str | None = None):
        self.entity = entity
        self.stage = stage            # derived with entity_stage when None
        self.proposed = proposed_changes
        self.merged = {**entity.current_version.metadata, **proposed_changes}

    def analyze(self) -> ImpactPlan:
        rows = []
        orchestrator = get_update_policy_class(self.entity.family)()
        changed_policy = orchestrator.get_policy_for_kind(self.entity.kind)
        changed_policy.stage = self.stage   # Planning when the kind has no stage

        # Downstream: changed entity's policy checks each child
        for child in downstream(self.entity):
            rows.extend(
                changed_policy.check_as_upstream(
                    self.entity, self.merged, child, child.current_version.metadata
                )
            )

        # Upstream: current entity's policy checks against each parent's proposed range
        for parent in upstream(self.entity):
            entity_policy = orchestrator.get_policy_for_kind(self.entity.kind)
            entity_policy.stage = self.stage
            rows.extend(
                entity_policy.check_as_downstream(
                    self.entity, self.entity.current_version.metadata,
                    parent, self.merged
                )
            )

        can_apply = not any(r.impact == 'conflict' for r in rows)
        return ImpactPlan(
            entity=self.entity,
            change_summary=self._build_change_summary(),
            impacts=rows,
            can_apply=can_apply,
        )

    def _build_change_summary(self) -> list[dict]:
        current = self.entity.current_version.metadata
        return [
            {'field': k, 'from': current.get(k), 'to': v}
            for k, v in self.proposed.items()
            if current.get(k) != v
        ]
```

---

### 7. Date Containment — Phase 1 Policy Implementation

The date comparison is shared by the date policies in `pipes/family/common/date_range.py`
(`range_impacts`, `changed_dates`). The logic lives in:
- `ProjectUpdatePolicy.check_as_upstream` — checks children against proposed project range
- `ProjectRunUpdatePolicy.check_as_upstream` — checks children against proposed run range
- `ProjectRunUpdatePolicy.check_as_downstream` — checks run dates against parent project range
- `ModelUpdatePolicy.check_as_upstream` / `check_as_downstream` — checks the descendants that carry dates (tasks; a model
  run has no dates) and the ancestors against the proposed model range

A date row is produced only for a date (`scheduled_start` or `scheduled_end`) that the proposed metadata changes, and only
while the changed entity is In Progress (ADR 0037 §4), so editing another field never repeats an old clash and a project
or run with no model run shows no date warnings. `ModelUpdatePolicy` also warns the project run whose `topology` names a
renamed model. `DatasetUpdatePolicy` warns the tasks of the same model run that list a renamed dataset, and
`TaskUpdatePolicy` warns for a dataset name newly listed in `input_datasets` or `output_datasets` that the task's model
run does not produce. `ModelRunUpdatePolicy` has no rule.

**Directional shrink rule:**
- `scheduled_start` increasing (later) AND child start < new start → `warning`
- `scheduled_end` decreasing (earlier) AND child end > new end → `warning`
- Expanding in any direction → no row emitted

**Every policy row is a `warning`, never `conflict`.** A `conflict` row comes from the Complete lock (ADR 0037 §4): a
change to a field outside the kind's editable-when-complete list of an entity that is Complete.

---

### 8. `ImpactRow` and `ImpactPlan` Dataclasses

```python
@dataclass
class ImpactRow:
    entity_id:     int
    entity_name:   str
    kind:          str
    direction:     Literal['upstream', 'downstream']
    field:         str | None
    current_value: Any
    impact:        Literal['warning', 'conflict']
    message:       str

@dataclass
class ImpactPlan:
    entity:         Entity
    change_summary: list[dict]   # [{"field": str, "from": Any, "to": Any}]
    impacts:        list[ImpactRow]
    can_apply:      bool

    def to_dict(self) -> dict: ...
```

`ImpactRow.impact` is `'warning' | 'conflict'` only — rows are created only when there is
something to say. Unaffected entities are not included in the response at all.

---

### 9. Planning and applying — `entity_update`

`pipes/domain/helpers/entity_update.py` is the only module that plans and applies a change; the update form
(`EntityUpdateBaseView`) calls it, and no REST endpoint does.

- `plan_changes(entity, changes, ...)` plans a **partial** dict (only the changed fields; an omitted key means
  unchanged) with `ImpactAnalyzer` and adds the Complete lock of ADR 0037 as `conflict` rows.
- `plan_update(entity, proposed, ...)` plans the **full** proposed metadata (an omitted stored key counts as removed, so
  the Complete lock can flag it).
- `apply_update(entity, proposed, user, complete=None)` strips UI keys, applies the kind's normaliser, then:
  1. Runs `plan_update` and refuses with reason `conflict` when `can_apply` is false (includes the Complete lock of
     ADR 0037); nothing is written
  2. Validates the full proposed metadata with the kind's validator (`VALIDATOR_MAP`; a kind without an entry keeps the
     schema-only check) and refuses with reason `invalid` on failure; nothing is written
  3. In one transaction, writes `EntityVersion.metadata` in place (`updated_by`, `updated_at` recorded), syncs
     `Entity.name`, runs the kind's `POST_APPLY_HOOKS` entry (ADR 0030 §2) and applies the optional Complete mark or
     reopen

`ImpactPlan.to_dict()` is the review step's plan payload: `entity_id`, `entity_kind`, `entity_name`, `change_summary`
(`[{"field", "from", "to"}]`), `impacts` (the `ImpactRow` fields) and `can_apply`. Zero `impacts` rows means nothing to
warn about. Editor (`min_level=3`) on the entity or on a project that owns it is required (`user_can_update`).

---

## Files

The plan is computed by these modules; no Django models or migrations are involved.

| File | Role |
|---|---|
| `pipes/domain/impact.py` | `FieldUpdatePolicy` Protocol, `ImpactAnalyzer` (with `stage`), `ImpactRow`, `ImpactPlan` |
| `pipes/family/common/policies.py` | `BaseUpdatePolicy` (`stage`, `in_progress`) |
| `pipes/family/common/date_range.py` | shared scheduled-date comparison |
| `pipes/family/contrib/default/policies/__init__.py` | Per-kind policy |
| `pipes/family/contrib/default/policies/DefaultUpdatePolicy.py` | Orchestrator |
| `pipes/family/contrib/default/policies/ProjectUpdatePolicy.py` | Per-kind policy |
| `pipes/family/contrib/default/policies/ProjectRunUpdatePolicy.py` | Per-kind policy |
| `pipes/family/contrib/default/policies/ModelUpdatePolicy.py` | Per-kind policy |
| `pipes/family/contrib/default/policies/ModelRunUpdatePolicy.py` | Per-kind policy |
| `pipes/family/contrib/default/policies/DatasetUpdatePolicy.py` | Per-kind policy |
| `pipes/family/contrib/default/policies/TaskUpdatePolicy.py` | Per-kind policy |
| `pipes/family/utils.py` | `get_update_policy_class(family)` |
| `pipes/domain/helpers/entity_update.py` | `plan_changes`, `plan_update`, `apply_update`, `validate_metadata`, `VALIDATOR_MAP`, `POST_APPLY_HOOKS`, `strip_ui_keys` |

---

## Scope

**In scope:**
- [x] `FieldUpdatePolicy` Protocol + `BaseUpdatePolicy`
- [x] `DefaultUpdatePolicy` orchestrator + per-kind policy classes
- [x] `get_update_policy_class()` in `pipes/family/utils.py`
- [x] `ImpactAnalyzer` + `ImpactRow` + `ImpactPlan`
- [x] Date containment logic (shrink → `warning`) in `ProjectUpdatePolicy` and
      `ProjectRunUpdatePolicy` (and model/model_run equivalents)
- [x] `conflict` severity through the Complete lock (ADR 0037)
- [x] Impact rows on the review step of the update page (ADR 0030)

**Deferred:**
- [ ] Edge attribute editing (`EntityRelationship.metadata`)
- [ ] `StatusTransitionWorkflow`, `OwnershipWorkflow`
- [ ] Bulk multi-entity update
- [ ] New `EntityVersion` row on apply (versioning ADR)
- [ ] Undo/redo after apply

---

## Consequences

- The update page is the only metadata editing surface; the pipeline viewers show metadata and open that page in a drawer.
- `ImpactAnalyzer` uses the existing `upstream()` / `downstream()` CTEs from
  `pipes/domain/utils.py` — no new traversal infrastructure.
- The policy layer (`pipes/family/contrib/<family>/policies/`) mirrors the validator layer
  exactly — any developer familiar with ADR 0008 knows where to look and how to extend it.
- Adding a new family's update policies requires only a new `policies/` directory and
  registration in `pipes/family/utils.py`. No changes to `domain`.
- Apply mutates `EntityVersion.metadata` in place (ADR 0004 §3). When a versioning ADR is implemented, Apply will create a
  new row instead.
- The update page validates, plans and applies through one module (`entity_update`), so every entry point to an update
  accepts the same input and reports the same impacts.
- Editor role (`min_level=3`) required to review and apply — consistent with config
  submission RBAC (ADR 0005).
- Date containment lives in per-kind policy methods (`ProjectUpdatePolicy`, `ProjectRunUpdatePolicy` and the model and
  model run equivalents), not in a separate workflow class.
