# ADR 0015 — Entity Attribute Update with Impact Plan

**Date:** 2026-07-07
**Updated:** 2026-07-07, 2026-11-06, 2026-11-30, 2026-12-01
**Status:** Accepted

---

## Context

The pipeline attribute panel (ADR 0009, ADR 0010) currently allows inline editing of
`EntityVersion.metadata` fields and saves immediately on "Save." This bypasses all
cross-entity constraint checks — for example, changing a project's `scheduled_end` to an
earlier date can silently put downstream project runs and model runs out of range. Blind
overwrites corrupt the constraint integrity of the entity graph.

The solution must:

1. Let users edit any metadata field (flat and nested) on any selected node in either pipeline viewer
2. Before writing to the DB, walk the **full** upstream and downstream DAG to identify all
   entities whose attributes conflict with or are warned by the proposed change
3. Present an impact plan for the user to review — surfacing only entities with something
   to say (`warning` or `conflict`) on both the attribute panel and the canvas
4. Apply the change to `EntityVersion.metadata` in place only when the user confirms and
   there are no blocking conflicts

Decisions:
- **UX:** same-page React state transition; no Django page navigation
- **Scope:** one entity at a time (one Submit per selected node)
- **Versioning:** mutate `EntityVersion.metadata` in place (versioning ADR is future work)
- **Impact depth:** full upstream + downstream DAG walk
- **Impact display:** only `warning` and `conflict` rows surfaced; unaffected entities omitted
- **Conflict severity:** all policy rows are `warning`; `conflict` comes from the Complete lock of ADR 0037, added by
  `plan_changes` in `pipes/domain/helpers/entity_update.py`, not by a policy
- **Directional rule:** shrinking a date window flags children; expanding never does
- **Policy location:** `pipes/family/contrib/<family>/policies/` — mirrors validator structure

---

## Decision

### 1. Attribute Panel — Three Modes

`AttributePanel.jsx` gains an explicit `mode` state machine:

```
view ──(any field edit)──► edit ──(Submit)──► impact
 ▲                           │                   │
 └──────────(Back/Cancel)────┴───────────────────┘
 ▲
 └──────────(Apply success)──────────────────────
```

| Mode | Panel content | Canvas |
|---|---|---|
| `view` | Read-only field display. No Submit. | Normal — no highlights |
| `edit` | All fields editable via `RecursiveFieldEditor`. Submit enabled when dirty. | Normal |
| `impact` | `ImpactPlanPanel` (change summary + affected entity rows + Apply/Back). | Affected nodes highlighted by impact status |

Root-entity default nodes (`id === '__project__'` or `id === '__run__'`) are editable. For `project`, `project_run`,
`team`, `model`, `model_run`, `dataset` and `task` nodes the panel's Edit button opens the update page of ADR 0030 in a drawer
(ADR 0031, ADR 0033, ADR 0034, ADR 0035, ADR 0036); the `edit` and `impact` modes below belong to the inline editor of a node
whose kind has no update page.
The real entity PK is injected into `projectMeta._entity_pk` by the Django template so
`AttributePanel` can build correct API URLs (`impactUrl`/`applyUrl` replace
`__entity_pk__` with `selectedNode.data._entity_pk || selectedNode.id`). The
`defaultNode` in each viewer spreads `projectMeta` into `data`, so `_entity_pk` flows
through automatically.

`mode` is local state inside `AttributePanel`. The viewer parent receives an
`onHighlightsChange(map)` callback that the panel calls on every mode transition.

---

### 2. Field Editor — `RecursiveFieldEditor`

`RecursiveFieldEditor` renders fields recursively rather than as flat inputs/textareas.
It dispatches on value type:

| Value type | Editor |
|---|---|
| ISO date string | `<input type="date">` |
| `boolean` | `<select>` Yes / No |
| `number` | `<input type="number">` |
| `string` ≤ 60 chars | `<input type="text">` |
| `string` > 60 chars or multiline | `<textarea>` |
| `object` (nested) | Collapsible `<details>`, recurses one level deep |
| `array` of primitives | `<textarea>` one item per line, parsed back on change |
| `array` of objects | Read-only via `renderValue` — Phase 2 |

Tracks `draftMetadata` (deep clone on node select) and `originalMetadata` (immutable
reference for diffing on Submit). Any change → `isDirty=true` → Submit enabled.

The editor sends no top-level `_`-prefixed key (`_entity_pk`, `_kind_label`) in its request bodies and hides those keys
from its tables. A top-level key that starts with `_` is UI-only for every kind: `strip_ui_keys` in
`pipes/domain/helpers/entity_update.py` removes such keys from the proposed metadata in `apply_update`, `plan_update` and
`plan_changes`, so `ImpactAnalyzeAPI`, `ImpactApplyAPI` and the update form never compare, plan, validate or store them.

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

### 9. Impact Analysis API — `ImpactAnalyzeAPI`

**Endpoint:** `POST /api/pipeline/impact/<entity_pk>/`

**RBAC:** Editor (`min_level=3`) on the parent project entity

**Request body:**

```json
{
  "proposed_changes": {
    "scheduled_start": "2026-03-01",
    "scheduled_end":   "2027-06-30"
  }
}
```

`proposed_changes` is a **partial** dict — only the changed fields, not the full metadata.

**Response shape:**

```json
{
  "entity_id":      42,
  "entity_kind":    "project",
  "entity_name":    "PIPES Demo Project",
  "change_summary": [
    { "field": "scheduled_start", "from": "2026-01-01", "to": "2026-03-01" }
  ],
  "impacts": [
    {
      "entity_id":      55,
      "entity_name":    "Phase 1 Run",
      "kind":           "project_run",
      "direction":      "downstream",
      "field":          "scheduled_start",
      "current_value":  "2026-02-15",
      "impact":         "warning",
      "message":        "project_run start 2026-02-15 falls before proposed start 2026-03-01."
    }
  ],
  "can_apply": true
}
```

Zero `impacts` rows = nothing to warn about; `can_apply: true`. `can_apply` is
authoritative — the Apply endpoint re-checks on the server before writing. The preview plans `proposed_changes` as a
patch (an omitted key means unchanged), while Apply receives the full metadata and treats an omitted stored key as
removed, so the Complete lock can flag a key on Apply that the preview did not.

---

### 10. Impact Apply API — `ImpactApplyAPI`

**Endpoint:** `POST /api/pipeline/apply/<entity_pk>/`

**RBAC:** Editor (`min_level=3`) on the parent project entity

**Request body:**

```json
{
  "metadata": { "...full proposed metadata..." }
}
```

**Behavior:**
1. Diff current metadata vs proposed → reconstruct `proposed_changes`
2. Re-run `ImpactAnalyzer` — HTTP 409 if `can_apply=False` (server-side guard, prevents
   client bypassing impact review; includes the Complete lock of ADR 0037)
3. Validate the full proposed metadata — HTTP 422 on failure. Kinds in the validator map of
   `pipes/domain/helpers/entity_update.py` (`project`) use their per-kind validator; other kinds use the per-kind
   Pydantic schema check
4. Mutate `EntityVersion.metadata` in place; sync `Entity.name` if name changed
5. Return `{ "entity_id": ..., "entity_name": ..., "metadata": { ...updated... } }`

On success, the frontend patches the matching node's `data` in the canvas nodes array
and resets `AttributePanel` to `view` mode with the refreshed data.

`ImpactAnalyzeAPI` delegates impact planning (`plan_changes`) and `ImpactApplyAPI` delegates validation, impact planning
and the version save (`apply_update`) to `pipes/domain/helpers/entity_update.py`; their URLs, request and response JSON and status codes are those described
here. The project overview also offers a form-based editor (Actions → Update Project) that runs the same shared
module and the same Editor gate (ADR 0030).

`POST /api/pipeline/metadata/<entity_pk>/` exists but is not called from the pipeline
viewers; `ImpactApplyAPI` is used for this instead. It answers 409 for a Complete entity (ADR 0037) without saving.

---

### 11. Canvas Highlighting

When the panel transitions to `impact` mode, it calls:

```js
onHighlightsChange({ 55: 'warning', 77: 'conflict' })
```

The viewer holds `nodeHighlights` state (`{ [entityId]: 'warning' | 'conflict' }`).
When non-empty, it merges highlight styles into nodes via `_highlight` prop before
passing to ReactFlow. `BaseNode.jsx` applies border overrides:

| Status | Border color | Shadow |
|---|---|---|
| `conflict` | `#dc3545` (red) | `0 0 0 2px #dc354540` |
| `warning` | `#ffc107` (amber) | `0 0 0 2px #ffc10740` |

Nodes not in `nodeHighlights` render normally — no green border, no visual noise on
unaffected nodes. On mode exit (Back, Cancel, Apply success), `onHighlightsChange({})`
clears all highlights.

---

### 12. Impact Plan Panel UI

When `mode === 'impact'`:

```
┌─────────────────────────────────┐
│  Impact Plan                    │
│  Project · PIPES Demo Project   │
├─────────────────────────────────┤
│  CHANGES                        │
│  scheduled_start  Jan 1 → Mar 1 │
├─────────────────────────────────┤
│  AFFECTED ENTITIES (2)          │
│  ● conflict  RPM Model Run v2   │
│    model_run · downstream       │
│    scheduled_end after proposed │
│                                 │
│  ▲ warning   Phase 1 Run        │
│    project_run · downstream     │
│    scheduled_start before start │
├─────────────────────────────────┤
│  [Back]         [Apply]         │
└─────────────────────────────────┘
```

- Sorted: `conflict` first, then `warning`
- Zero rows: "No conflicts or warnings detected." + Apply enabled
- Apply grayed (`disabled`) when any `conflict` present; blue `#0079C2` when `can_apply=true`
- **Back** → returns to `edit` mode with `draftMetadata` restored
- Icons: `●` red = conflict, `▲` amber = warning

---

### 13. Frontend Component Tree

```
AttributePanel (mode: view | edit | impact)
├── RecursiveFieldEditor           (mode=edit)
│   ├── PrimitiveFieldInput        input / textarea / date / number / boolean select
│   ├── NestedObjectSection        collapsible <details>, one level deep
│   └── ArrayPrimitiveInput        textarea one item per line
├── ImpactPlanPanel                (mode=impact)
│   ├── ChangeSummarySection
│   ├── ImpactRowList              sorted conflict → warning
│   └── ActionBar                  Back + Apply
└── ActionBar                      (mode=edit) Submit only
```

New props added to `AttributePanel`:

```jsx
<AttributePanel
  selectedNode={selectedNode || defaultNode}
  selectedEdge={selectedEdge}
  csrfToken={csrfToken}
  impactUrl="/api/pipeline/impact/__entity_pk__/"
  applyUrl="/api/pipeline/apply/__entity_pk__/"
  onHighlightsChange={setNodeHighlights}
  onNodeDataUpdated={handleNodeDataUpdated}
/>
```

`handleNodeDataUpdated(entityId, newMetadata)` in the viewer patches the matching node's
`data` in-place so the canvas immediately reflects applied changes.

---

## URL Structure

```
# API — all in pipes/project/apis/
POST /api/pipeline/impact/<entity_pk>/    → ImpactAnalyzeAPI   Editor+
POST /api/pipeline/apply/<entity_pk>/     → ImpactApplyAPI     Editor+
```

---

## Files Changed

No new Django models or migrations are required.

| File | Change |
|---|---|
| `pipes/domain/impact.py` | New — `FieldUpdatePolicy` Protocol, `ImpactAnalyzer` (with `stage`), `ImpactRow`, `ImpactPlan` |
| `pipes/family/common/policies.py` | New — `BaseUpdatePolicy` (`stage`, `in_progress`) |
| `pipes/family/common/date_range.py` | New — shared scheduled-date comparison |
| `pipes/family/contrib/default/policies/__init__.py` | New |
| `pipes/family/contrib/default/policies/DefaultUpdatePolicy.py` | New — orchestrator |
| `pipes/family/contrib/default/policies/ProjectUpdatePolicy.py` | New |
| `pipes/family/contrib/default/policies/ProjectRunUpdatePolicy.py` | New |
| `pipes/family/contrib/default/policies/ModelUpdatePolicy.py` | New |
| `pipes/family/contrib/default/policies/ModelRunUpdatePolicy.py` | New |
| `pipes/family/contrib/default/policies/DatasetUpdatePolicy.py` | New |
| `pipes/family/contrib/default/policies/TaskUpdatePolicy.py` | New |
| `pipes/family/utils.py` | Add `get_update_policy_class(family)` |
| `pipes/project/apis/ImpactAnalyzeAPI.py` | New |
| `pipes/project/apis/ImpactApplyAPI.py` | New |
| `pipes/project/urls.py` | Two new URL patterns |
| `reactflow/src/common/AttributePanel.jsx` | Three-mode state machine, `RecursiveFieldEditor`, `ImpactPlanPanel` |
| `reactflow/src/common/nodes/BaseNode.jsx` | `_highlight` prop → border/shadow override |
| `reactflow/src/project-pipeline/ProjectPipelineViewer.jsx` | `nodeHighlights` state, `onHighlightsChange`, `onNodeDataUpdated`, `defaultNode` with `_entity_pk` spread |
| `reactflow/src/project-run-pipeline/ProjectRunPipelineViewer.jsx` | Same additions |
| `pipes/project/templates/project-pipeline.html` | Injects `projectMeta._entity_pk = {{ entity.pk }}` so default node API URLs resolve correctly |

---

## Phase 1 Scope

**In scope:**
- [x] `FieldUpdatePolicy` Protocol + `BaseUpdatePolicy`
- [x] `DefaultUpdatePolicy` orchestrator + 6 per-kind policy classes
- [x] `get_update_policy_class()` in `pipes/family/utils.py`
- [x] `ImpactAnalyzer` + `ImpactRow` + `ImpactPlan`
- [x] Date containment logic (shrink → `warning`) in `ProjectUpdatePolicy` and
      `ProjectRunUpdatePolicy` (and model/model_run equivalents)
- [x] `ImpactAnalyzeAPI` + `ImpactApplyAPI`
- [x] `conflict` severity through the Complete lock (ADR 0037)
- [x] `AttributePanel` three-mode state machine
- [x] `RecursiveFieldEditor` (flat + nested object + primitive array)
- [x] `ImpactPlanPanel` (change summary + impact rows + Apply/Back)
- [x] Canvas highlighting (`warning` amber, `conflict` red; no green for unaffected)
- [x] `onNodeDataUpdated` callback to refresh canvas node after Apply
- [x] Works in both `ProjectPipelineViewer` and `ProjectRunPipelineViewer`

**Deferred to Phase 2:**
- [ ] Editing arrays of objects (`topology`, `handoffs`, `members`) inline
- [ ] Edge attribute editing (`EntityRelationship.metadata`)
- [ ] `StatusTransitionWorkflow`, `OwnershipWorkflow`
- [ ] Bulk multi-entity Submit
- [ ] New `EntityVersion` row on Apply (versioning ADR)
- [ ] Undo/redo after Apply

---

## Consequences

- The pipeline viewers become the primary metadata editing surface, not a side-channel Save.
- `ImpactAnalyzer` uses the existing `upstream()` / `downstream()` CTEs from
  `pipes/domain/utils.py` — no new traversal infrastructure.
- The policy layer (`pipes/family/contrib/<family>/policies/`) mirrors the validator layer
  exactly — any developer familiar with ADR 0008 knows where to look and how to extend it.
- Adding a new family's update policies requires only a new `policies/` directory and
  registration in `pipes/family/utils.py`. No changes to `domain`.
- Apply mutates `EntityVersion.metadata` in place, consistent with current Save behavior
  (ADR 0004 §3). When a versioning ADR is implemented, Apply will create a new row instead.
- The attribute panel and the form-based editor of ADR 0030 validate and plan through one module, so both surfaces
  accept the same input and report the same impacts.
- Editor role (`min_level=3`) required for Submit and Apply — consistent with config
  submission RBAC (ADR 0005).
- `DateContainmentWorkflow` in the original draft is superseded by per-kind policy methods.
  ADR 0008 §4 cross-reference updated accordingly.
