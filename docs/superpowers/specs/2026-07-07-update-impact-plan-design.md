# Update Impact Plan — Design Spec

**Date:** 2026-07-07
**ADR:** 0015-update-impact-plan.md
**Status:** Approved for implementation

---

## Problem

The pipeline attribute panel currently saves `EntityVersion.metadata` directly with no
cross-entity constraint checks. Changing a project's `scheduled_end` to an earlier date
can silently put downstream project runs and model runs out of range. The system needs to
intercept changes, walk the full entity DAG, surface violations before writing, and let
the user review and confirm.

---

## Decisions Made During Brainstorming

| Question | Decision |
|---|---|
| UX navigation | Same-page React state transition — no Django page navigation |
| Submit scope | One entity at a time per Submit |
| Versioning | Mutate `EntityVersion.metadata` in place; versioning ADR is future work |
| Impact depth | Full upstream + downstream DAG walk |
| `valid` rows in impact plan | Omitted — only `warning` and `conflict` surface |
| Frozen/conflict definition Phase 1 | Purely mathematical: does a child's date fall outside the proposed parent range? No status-field check. |
| Directional rule | Shrinking a window flags children; expanding never does |
| Policy location | `pipes/family/contrib/<family>/policies/` — mirrors validator structure exactly |
| Catalog consideration | Excluded — catalog items do not affect pipeline update logic |

---

## Layer Architecture

```
pipes/domain/impact.py
    FieldUpdatePolicy      Protocol (interface only — no logic)
    ImpactAnalyzer         walks DAG, dispatches to policies, collects ImpactRows
    ImpactRow              dataclass
    ImpactPlan             dataclass

pipes/family/common/policies.py
    BaseUpdatePolicy       concrete base, default no-op check_as_upstream / check_as_downstream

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
- `domain` defines the `FieldUpdatePolicy` Protocol — no family imports
- `family/common` implements `BaseUpdatePolicy` — imports from `domain`
- `family/contrib/default/policies/` implements per-kind logic — imports from `family/common`
- `ImpactAnalyzer` calls `get_update_policy_class()` at runtime — no hardcoded family imports

---

## `FieldUpdatePolicy` Protocol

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
        Return ImpactRows only for warnings or conflicts.
        Empty list = child is unaffected.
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
        Return ImpactRows only for warnings or conflicts.
        Empty list = entity is unaffected.
        """
        ...
```

---

## `BaseUpdatePolicy`

```python
# pipes/family/common/policies.py

class BaseUpdatePolicy:
    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        return []

    def check_as_downstream(self, entity, entity_metadata, parent, proposed) -> list:
        return []
```

Per-kind policies override only the methods relevant to their kind. A `TaskUpdatePolicy`
only needs `check_as_downstream` (tasks are leaf nodes — nothing downstream). A
`ProjectUpdatePolicy` only needs `check_as_upstream` (projects have no upstream parent
in the default family hierarchy).

---

## `DefaultUpdatePolicy` Orchestrator

```python
# pipes/family/contrib/default/policies/DefaultUpdatePolicy.py

from .ProjectUpdatePolicy import ProjectUpdatePolicy
from .ProjectRunUpdatePolicy import ProjectRunUpdatePolicy
from .ModelUpdatePolicy import ModelUpdatePolicy
from .ModelRunUpdatePolicy import ModelRunUpdatePolicy
from .DatasetUpdatePolicy import DatasetUpdatePolicy
from .TaskUpdatePolicy import TaskUpdatePolicy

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

`get_update_policy_class('default')` returns `DefaultUpdatePolicy`.

---

## `ImpactAnalyzer` Flow

```python
# pipes/domain/impact.py

class ImpactAnalyzer:
    def __init__(self, entity: Entity, proposed_changes: dict):
        self.entity = entity
        self.proposed = proposed_changes
        self.merged = {**entity.current_version.metadata, **proposed_changes}

    def analyze(self) -> ImpactPlan:
        rows = []
        orchestrator = get_update_policy_class(self.entity.family)()
        changed_entity_policy = orchestrator.get_policy_for_kind(self.entity.kind)

        # Downstream: changed entity's policy checks each child
        for child in downstream(self.entity):
            child_metadata = child.current_version.metadata
            rows.extend(
                changed_entity_policy.check_as_upstream(
                    self.entity, self.merged, child, child_metadata
                )
            )

        # Upstream: each parent's child policy checks against proposed
        for parent in upstream(self.entity):
            entity_policy = orchestrator.get_policy_for_kind(self.entity.kind)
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

## `DateContainmentWorkflow` — Phase 1 Implementation

Phase 1 ships one meaningful policy: date containment. It lives in
`ProjectUpdatePolicy.check_as_upstream` and `ProjectRunUpdatePolicy.check_as_downstream`
(and equivalently for project_run→model, model→model_run).

**Rule — directional shrink check:**
- `scheduled_start` increasing (later) → new start > child's start → `warning`
- `scheduled_end` decreasing (earlier) → new end < child's end → `warning`
- Expanding in any direction → no row emitted

**All date violations in Phase 1 are `warning`, never `conflict`.** `conflict` is reserved
for when per-entity frozen/lock logic is introduced in a future ADR.

```python
# ProjectUpdatePolicy.check_as_upstream — example

def check_as_upstream(self, entity, proposed, child, child_metadata):
    rows = []
    new_start = proposed.get('scheduled_start')
    new_end = proposed.get('scheduled_end')
    child_start = child_metadata.get('scheduled_start')
    child_end = child_metadata.get('scheduled_end')

    if new_start and child_start and new_start > child_start:
        rows.append(ImpactRow(
            entity_id=child.pk,
            entity_name=child.name,
            kind=child.kind,
            direction='downstream',
            field='scheduled_start',
            current_value=child_start,
            impact='warning',
            message=f"{child.kind} start {child_start[:10]} falls before proposed start {new_start[:10]}.",
        ))

    if new_end and child_end and new_end < child_end:
        rows.append(ImpactRow(
            entity_id=child.pk,
            entity_name=child.name,
            kind=child.kind,
            direction='downstream',
            field='scheduled_end',
            current_value=child_end,
            impact='warning',
            message=f"{child.kind} end {child_end[:10]} falls after proposed end {new_end[:10]}.",
        ))

    return rows
```

`check_as_downstream` mirrors this: checks whether the proposed parent range (passed as
`proposed` from the analyzer) would contain the current entity's dates.

---

## Dataclasses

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

Note: `valid` is removed from `ImpactRow.impact` — rows are only created when there is
something to say. Entities not mentioned = unaffected.

---

## Backend APIs

### `ImpactAnalyzeAPI` — `POST /api/pipeline/impact/<entity_pk>/`

- **RBAC:** Editor (`min_level=3`) on parent project
- **Request:** `{ "proposed_changes": { "scheduled_start": "2026-03-01" } }` — partial dict
- **Response:**

```json
{
  "entity_id": 42,
  "entity_kind": "project",
  "entity_name": "PIPES Demo Project",
  "change_summary": [
    { "field": "scheduled_start", "from": "2026-01-01", "to": "2026-03-01" }
  ],
  "impacts": [
    {
      "entity_id": 55, "entity_name": "Phase 1 Run", "kind": "project_run",
      "direction": "downstream", "field": "scheduled_start",
      "current_value": "2026-02-15", "impact": "warning",
      "message": "project_run start 2026-02-15 falls before proposed start 2026-03-01."
    }
  ],
  "can_apply": true
}
```

Zero `impacts` rows = nothing to warn about; `can_apply: true`.

---

### `ImpactApplyAPI` — `POST /api/pipeline/apply/<entity_pk>/`

- **RBAC:** Editor (`min_level=3`) on parent project
- **Request:** `{ "metadata": { ...full proposed metadata... } }`
- **Behavior:**
  1. Diff current vs proposed → reconstruct `proposed_changes`
  2. Re-run `ImpactAnalyzer` — HTTP 409 if `can_apply=False` (server-side guard)
  3. Run per-kind Pydantic schema validation on full proposed metadata — HTTP 422 on failure
  4. Mutate `EntityVersion.metadata` in place; sync `Entity.name` if name changed
- **Response:** `{ "entity_id": 42, "entity_name": "...", "metadata": { ...updated... } }`

The existing `POST /api/pipeline/metadata/<entity_pk>/` endpoint is retained but no longer
called from pipeline viewers.

---

## Frontend

### `AttributePanel` — Three Modes

```
view ──(any field edit)──► edit ──(Submit)──► impact
 ▲                           │                   │
 └──────────(Back/Cancel)────┴───────────────────┘
 ▲
 └──────────(Apply success)──────────────────────
```

- **`view`:** read-only display, no buttons. Root-entity default nodes (`__project__`, `__run__`) are permanently `view` — no editing.
- **`edit`:** `RecursiveFieldEditor` active. Submit enabled when `isDirty`. Cancel → `view`, draft discarded.
- **`impact`:** `ImpactPlanPanel` replaces field editor. Back → `edit`, draft restored. Apply enabled only when `can_apply=true`.

---

### `RecursiveFieldEditor` — Type Dispatch

| Value type | Editor |
|---|---|
| ISO date string | `<input type="date">` |
| `boolean` | `<select>` Yes / No |
| `number` | `<input type="number">` |
| `string` ≤ 60 chars | `<input type="text">` |
| `string` > 60 chars | `<textarea>` |
| `object` (nested) | Collapsible `<details>`, one level deep |
| `array` of primitives | `<textarea>` one item per line |
| `array` of objects | Read-only — Phase 2 |

Tracks `draftMetadata` (deep clone on node select) and `originalMetadata` (immutable reference for diff on Submit).

---

### `ImpactPlanPanel` — Impact Mode UI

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
- Zero rows → "No conflicts or warnings detected." + Apply enabled
- Apply grayed when any `conflict` present; blue `#0079C2` when `can_apply=true`
- Icons: `●` red = conflict, `▲` amber = warning

---

### Canvas Highlighting

`AttributePanel` calls `onHighlightsChange(map)` when entering `impact` mode:

```js
onHighlightsChange({ 55: 'warning', 77: 'conflict' })
```

On mode exit (Back, Cancel, Apply): `onHighlightsChange({})` clears all highlights.

Viewer merges into nodes via `_highlight` prop. `BaseNode.jsx` border overrides:

| Status | Border | Shadow |
|---|---|---|
| `conflict` | `#dc3545` | `0 0 0 2px #dc354540` |
| `warning` | `#ffc107` | `0 0 0 2px #ffc10740` |

Nodes not in the map render normally — no green border, no noise on unaffected nodes.

---

### New `AttributePanel` Props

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
`data` in-place — canvas reflects applied changes immediately, no page reload.

---

## Component Structure

```
AttributePanel (mode: view | edit | impact)
├── RecursiveFieldEditor           (mode=edit)
│   ├── PrimitiveFieldInput        input / textarea / date / number / boolean
│   ├── NestedObjectSection        collapsible <details>, recurses one level
│   └── ArrayPrimitiveInput        textarea, one item per line
├── ImpactPlanPanel                (mode=impact)
│   ├── ChangeSummarySection
│   ├── ImpactRowList              sorted conflict → warning
│   └── ActionBar                  Back + Apply
└── ActionBar                      (mode=edit) Submit only
```

---

## URL Summary

```
POST /api/pipeline/impact/<entity_pk>/    ImpactAnalyzeAPI   Editor+
POST /api/pipeline/apply/<entity_pk>/     ImpactApplyAPI     Editor+
```

---

## Files Changed

| File | Change |
|---|---|
| `pipes/domain/impact.py` | New — `FieldUpdatePolicy` Protocol, `ImpactAnalyzer`, `ImpactRow`, `ImpactPlan` |
| `pipes/family/common/policies.py` | New — `BaseUpdatePolicy` |
| `pipes/family/contrib/default/policies/__init__.py` | New |
| `pipes/family/contrib/default/policies/DefaultUpdatePolicy.py` | New — orchestrator |
| `pipes/family/contrib/default/policies/ProjectUpdatePolicy.py` | New |
| `pipes/family/contrib/default/policies/ProjectRunUpdatePolicy.py` | New |
| `pipes/family/contrib/default/policies/ModelUpdatePolicy.py` | New |
| `pipes/family/contrib/default/policies/ModelRunUpdatePolicy.py` | New |
| `pipes/family/contrib/default/policies/DatasetUpdatePolicy.py` | New |
| `pipes/family/contrib/default/policies/TaskUpdatePolicy.py` | New |
| `pipes/family/utils.py` | Add `get_update_policy_class(family)` |
| `pipes/myspace/apis/ImpactAnalyzeAPI.py` | New |
| `pipes/myspace/apis/ImpactApplyAPI.py` | New |
| `pipes/myspace/urls.py` | Two new URL patterns |
| `reactflow/src/common/AttributePanel.jsx` | Three-mode state machine, RecursiveFieldEditor, ImpactPlanPanel |
| `reactflow/src/common/nodes/BaseNode.jsx` | `_highlight` prop → border/shadow override |
| `reactflow/src/project-pipeline/ProjectPipelineViewer.jsx` | `nodeHighlights` state, `onHighlightsChange`, `onNodeDataUpdated` |
| `reactflow/src/project-run-pipeline/ProjectRunPipelineViewer.jsx` | Same additions |

No new Django models or migrations required.

---

## Phase 1 Scope

**In scope:**
- `FieldUpdatePolicy` Protocol + `BaseUpdatePolicy`
- `DefaultUpdatePolicy` orchestrator + all 6 per-kind policy classes
- `get_update_policy_class()` in `pipes/family/utils.py`
- `ImpactAnalyzer` + `ImpactRow` + `ImpactPlan`
- `DateContainmentWorkflow` logic inside `ProjectUpdatePolicy` and `ProjectRunUpdatePolicy` (date shrink → `warning`)
- `ImpactAnalyzeAPI` + `ImpactApplyAPI`
- `AttributePanel` three-mode state machine
- `RecursiveFieldEditor` (flat + nested object + primitive array)
- `ImpactPlanPanel` (change summary + impact rows + Apply/Back)
- Canvas highlighting for `warning` and `conflict`
- Works in both `ProjectPipelineViewer` and `ProjectRunPipelineViewer`

**Deferred to Phase 2:**
- `conflict` severity (per-entity frozen/lock logic)
- Editing arrays of objects (`topology`, `handoffs`, `members`)
- Edge attribute editing (`EntityRelationship.metadata`)
- `StatusTransitionWorkflow`, `OwnershipWorkflow`
- Bulk multi-entity Submit
- New `EntityVersion` row on Apply (versioning ADR)
- Undo/redo after Apply
