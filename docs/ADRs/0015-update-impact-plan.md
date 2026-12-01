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
   something to say (`info`, `warning` or `conflict`)
4. Apply the change to `EntityVersion.metadata` in place only when there is no blocking conflict and, when the plan has
   a warning, the user has confirmed it

Decisions:
- **UX:** the server-rendered update page of ADR 0030 (edit, review, apply); the pipeline panel opens it in a drawer (ADR 0031)
- **Scope:** one entity at a time
- **Versioning:** mutate `EntityVersion.metadata` in place (versioning ADR is future work)
- **Impact depth:** full upstream + downstream DAG walk
- **Impact display:** `info`, `warning` and `conflict` rows surfaced; unaffected entities omitted
- **Severities** (ADR 0038 §6): `info` is shown only, `warning` needs the user's confirmation (`confirm_warnings`),
  `conflict` blocks the apply. The rows of the entity's own changed fields come from the field-rules engine
  (`evaluate`, ADR 0038 §8), which `plan_changes` in `pipes/domain/helpers/entity_update.py` runs after the policies; the
  policies add the rows that need another entity
- **Directional rule:** narrowing a date range flags the descendants that fall outside it; extending gives one `info` row
  (ADR 0038 §5)
- **Policy location:** `pipes/family/contrib/<family>/policies/` — mirrors validator structure

---

## Decision

### 1. Where the plan is shown

The impact plan appears on the review step of the update page (`entity-update.html`, `partials/entity-update-body.html`,
ADR 0030 §4): a table of the changed fields, then one row per affected entity (name, kind, field, current value,
severity badge, message), ordered `conflict`, `warning`, `info`. Apply is disabled and a notice is shown while any row is
a `conflict`; while a row is a `warning` and none is a `conflict`, Apply stays disabled until the user ticks "I have
reviewed these impacts" (ADR 0038 §6).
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
    BaseUpdatePolicy       concrete base — default no-op implementations; `stage`, `in_progress`

pipes/family/common/date_range.py
    date_impacts           the date rule of ADR 0038 §5, called by the field-rules engine

pipes/family/contrib/default/policies/
    __init__.py
    DefaultUpdatePolicy.py     orchestrator: maps kind → policy class
    ProjectUpdatePolicy.py
    ProjectRunUpdatePolicy.py
    ModelUpdatePolicy.py
    ModelRunUpdatePolicy.py
    DatasetUpdatePolicy.py
    TaskUpdatePolicy.py
    TeamUpdatePolicy.py
    field_rules/               field types, named exceptions and the `evaluate` engine (ADR 0038)
        __init__.py            FieldType, Context, evaluate, complete_editable
        project.py project_run.py model.py model_run.py dataset.py task.py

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
        Return rows only for what the change affects. Empty list = child unaffected.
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
        Return rows only for what the change affects. Empty list = entity unaffected.
        """
        ...
```

`BaseUpdatePolicy` in `pipes/family/common/policies.py` implements both methods as no-ops
returning `[]`. It also carries the changed entity's `stage` (`planning`, `in_progress` or `complete`, ADR 0037), which
`ImpactAnalyzer` sets on the policy before calling it; `in_progress` is true only in the In Progress stage. A graph rule
of a kind policy fires only when the field it watches changed and only while the entity is In Progress. Per-kind policies override only the methods relevant to their kind:
- Leaf nodes (e.g. `TaskUpdatePolicy`) only need `check_as_downstream`
- A kind with no graph rule (`ProjectUpdatePolicy`, `ProjectRunUpdatePolicy`, `ModelRunUpdatePolicy`) overrides neither;
  its rows come from the field-rules engine (ADR 0038)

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
    'team':        TeamUpdatePolicy,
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

        # Downstream (only for a policy that overrides check_as_upstream): the changed entity's
        # policy checks each child; the children's current versions are prefetched in one query
        current_versions = Prefetch(
            'versions', queryset=EntityVersion.objects.filter(is_current=True), to_attr='current_versions',
        )
        for child in downstream(self.entity).prefetch_related(current_versions):
            child_meta = child.current_versions[0].metadata if child.current_versions else {}
            rows.extend(
                changed_policy.check_as_upstream(self.entity, self.merged, child, child_meta)
            )

        # Upstream (only for a policy that overrides check_as_downstream): the changed entity's
        # policy checks against each ancestor
        for parent in upstream(self.entity):
            rows.extend(
                changed_policy.check_as_downstream(
                    self.entity, self.entity.current_version.metadata,
                    parent, self.merged
                )
            )

        for row in rows:
            check_impact_level(row.impact)   # ValueError for a severity outside info/warning/conflict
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

### 7. Date containment and field rules

The rows of the entity's own changed fields come from the field-rules engine in
`pipes/family/contrib/default/policies/field_rules/` (ADR 0038): each field has a type (Structural, Key Non-structural,
Non-structural), and the type, the entity's stage and the kind's named exceptions decide the row. The date rows for a
project, project run, model and task come from one module, `pipes/family/common/date_range.py` (`date_impacts`, ADR 0038
§5), which the engine calls; no policy compares dates itself. The kind policies keep only the rules that need another
entity:

- `ModelUpdatePolicy` warns the project run whose `topology` names a renamed model;
- `DatasetUpdatePolicy` warns the tasks of the same model run that list a renamed dataset;
- `TaskUpdatePolicy` warns for a dataset name newly listed in `input_datasets` or `output_datasets` that the task's model
  run does not produce;
- `TeamUpdatePolicy` warns the models that name a renamed team as their `modeling_team`.

These graph rules fire only while the changed entity is In Progress (ADR 0037 §4), except the team rule. A date row is
produced only for a date (`scheduled_start` or `scheduled_end`) that the proposed metadata changes.

**Directional rule** (ADR 0038 §5):
- Narrowing (end earlier, start later): a descendant that falls outside the new range gets a row by its stage; a
  descendant that still fits gets none.
- Extending in any direction: one `info` row on the entity, no row per descendant.
- A date outside an ancestor's range: a row on the entity (Planning `info`, In Progress `warning`).

**Severities.** A policy row is a `warning` (graph rules). A `conflict` comes from the engine: a Complete entity's locked
field, a date that a started descendant cannot follow, a fixed field. `info` rows record a change that needs no step
(ADR 0038 §6).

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
    impact:        Literal['info', 'warning', 'conflict']
    message:       str

@dataclass
class ImpactPlan:
    entity:         Entity
    change_summary: list[dict]   # [{"field": str, "from": Any, "to": Any}]
    impacts:        list[ImpactRow]
    can_apply:      bool

    @property
    def needs_confirm(self) -> bool: ...   # any row is a warning

    def to_dict(self) -> dict: ...
```

`ImpactRow.impact` is `'info' | 'warning' | 'conflict'` (`IMPACT_LEVELS`; another value raises `ValueError`) — rows are
created only when there is something to say. Unaffected entities are not included in the response at all.

---

### 9. Planning and applying — `entity_update`

`pipes/domain/helpers/entity_update.py` is the only module that plans and applies a change; the update form
(`EntityUpdateBaseView`) calls it, and no REST endpoint does.

- `plan_changes(entity, changes, ...)` plans a **partial** dict (only the changed fields; an omitted key means
  unchanged) with `ImpactAnalyzer`, then appends the rows of the field-rules engine (`evaluate`, ADR 0038), which read the
  whole proposed metadata; a `conflict` row from the engine makes the plan unappliable.
- `plan_update(entity, proposed, ...)` plans the **full** proposed metadata (an omitted stored key counts as changed, so
  the engine sees it).
- `apply_update(entity, proposed, user, complete=None, confirm_warnings=False)` strips UI keys, applies the kind's
  normaliser, then:
  1. Runs `plan_update` and refuses with reason `conflict` when `can_apply` is false; nothing is written
  2. Validates the full proposed metadata with the kind's validator (`VALIDATOR_MAP`; a kind without an entry keeps the
     schema-only check) and refuses with reason `invalid` on failure; nothing is written
  3. Refuses with reason `unconfirmed` when the plan has a warning (`needs_confirm`) and `confirm_warnings` is false;
     nothing is written
  4. In one transaction, writes `EntityVersion.metadata` in place (`updated_by`, `updated_at` recorded), syncs
     `Entity.name`, runs the kind's `POST_APPLY_HOOKS` entry (ADR 0030 §2) and applies the optional Complete mark or
     reopen

`ImpactPlan.to_dict()` is the review step's plan payload: `entity_id`, `entity_kind`, `entity_name`, `change_summary`
(`[{"field", "from", "to"}]`), `impacts` (the `ImpactRow` fields), `can_apply` and `needs_confirm`. Zero `impacts` rows means nothing to
warn about. Editor (`min_level=3`) on the entity or on a project that owns it is required (`user_can_update`).

---

## Files

The plan is computed by these modules; no Django models or migrations are involved.

| File | Role |
|---|---|
| `pipes/domain/impact.py` | `FieldUpdatePolicy` Protocol, `ImpactAnalyzer` (with `stage`), `ImpactRow`, `ImpactPlan` (`needs_confirm`), `IMPACT_LEVELS` |
| `pipes/family/common/policies.py` | `BaseUpdatePolicy` (`stage`, `in_progress`) |
| `pipes/family/common/date_range.py` | the date rule (`date_impacts`, ADR 0038 §5) |
| `pipes/family/contrib/default/policies/__init__.py` | Per-kind policy |
| `pipes/family/contrib/default/policies/DefaultUpdatePolicy.py` | Orchestrator |
| `pipes/family/contrib/default/policies/ProjectUpdatePolicy.py` | Per-kind policy |
| `pipes/family/contrib/default/policies/ProjectRunUpdatePolicy.py` | Per-kind policy |
| `pipes/family/contrib/default/policies/ModelUpdatePolicy.py` | Per-kind policy |
| `pipes/family/contrib/default/policies/ModelRunUpdatePolicy.py` | Per-kind policy |
| `pipes/family/contrib/default/policies/DatasetUpdatePolicy.py` | Per-kind policy |
| `pipes/family/contrib/default/policies/TaskUpdatePolicy.py` | Per-kind policy |
| `pipes/family/contrib/default/policies/TeamUpdatePolicy.py` | Per-kind policy |
| `pipes/family/contrib/default/policies/field_rules/` | Field types, named exceptions and `evaluate` (ADR 0038) |
| `pipes/family/utils.py` | `get_update_policy_class(family)` |
| `pipes/domain/helpers/entity_update.py` | `plan_changes`, `plan_update`, `apply_update` (`confirm_warnings`), `validate_metadata`, `VALIDATOR_MAP`, `POST_APPLY_HOOKS`, `strip_ui_keys` |

---

## Scope

**In scope:**
- [x] `FieldUpdatePolicy` Protocol + `BaseUpdatePolicy`
- [x] `DefaultUpdatePolicy` orchestrator + per-kind policy classes
- [x] `get_update_policy_class()` in `pipes/family/utils.py`
- [x] `ImpactAnalyzer` + `ImpactRow` + `ImpactPlan`
- [x] Date containment logic in the shared date rule (`date_range.py`), called by the field-rules engine
- [x] `info`, `warning` and `conflict` severities and the confirm step (ADR 0038)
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
- Date containment lives in the shared date rule (`date_range.py`), not in per-kind policy methods or a separate workflow
  class; the engine of ADR 0038 calls it.
