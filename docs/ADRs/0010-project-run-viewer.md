# ADR 0010 — Project Run Viewer

**Date:** 2026-06-15
**Updated:** 2026-06-16, 2026-06-17, 2026-06-24, 2026-10-07, 2026-11-06, 2026-11-30, 2026-12-01
**Status:** Accepted

---

## Context

Each project run represents a specific execution of a project's models under a defined set
of scenarios and assumptions. Within a project run, models are not independent — they exchange
data through structured handoffs. Understanding which model feeds which, and what data is
transferred, is critical for coordination across modeling teams.

The Pipeline view (ADR 0009) shows the full entity graph for a project. The Project Run viewer
is a focused, purpose-built view scoped to one project run: it shows only the model nodes and
the directed handoff edges between them. This is distinct from the Pipeline view in both data
scope (models only, not the full downstream DAG) and interaction model (edges are first-class
selectable objects that display handoff metadata in the attribute panel).

This ADR documents:

1. The `ModelHandoff` and `ModelTopology` schema additions
2. The `EntityRelationship.metadata` field for storing per-edge handoff data
3. How config submission creates and maintains handoff edges
4. The `ProjectRunDetailView` Django view, URL, and template
5. The `ProjectRunLoadAPI` and `ProjectRunSaveAPI` endpoints
6. The React frontend: `ProjectRunViewer`, reuse of `ModelNode` and extended `AttributePanel`

---

## Decision

### 1. Topology Schema

Two new Pydantic models are added to `pipes/family/contrib/default/schemas/model.py`,
alongside the existing `ModelSchema` and `ScenarioMapping`:

```python
class ModelHandoff(BaseModel):
    description: str
    scheduled_start: Optional[str] = ""
    scheduled_end: str
    notes: str = ""

class ModelTopology(BaseModel):
    from_model: str
    to_model: str
    handoffs: list[ModelHandoff] = []
```

`ProjectRunSchema` in `pipes/family/contrib/default/schemas/project_run.py` gains a
`topology` field:

```python
from pipes.family.contrib.default.schemas.model import ModelTopology

class ProjectRunSchema(BaseModel):
    ...
    topology: list[ModelTopology] = []
```

A TOML config expressing topology looks like:

```toml
[[project_runs.topology]]
from_model = "dsgrid"
to_model = "rpm"

  [[project_runs.topology.handoffs]]
  description = "8760 system-level load profiles at the RS nodal level"
  scheduled_start = ""
  scheduled_end = "2023-06-30"
  notes = ""

  [[project_runs.topology.handoffs]]
  description = "EV locations"
  scheduled_start = ""
  scheduled_end = "2023-07-10"
  notes = ""
```

`topology` defaults to `[]` — existing configs without topology are valid and produce a
project run diagram with model nodes but no handoff edges.

---

### 2. `EntityRelationship.metadata` Field

`EntityRelationship` in `pipes/domain/models.py` gains a `metadata` JSONField:

```python
class EntityRelationship(models.Model):
    ...
    metadata = models.JSONField(default=dict, blank=True)
```

This stores per-edge structured data. For `label='handoff'` edges, `metadata` holds:

```json
{
  "handoffs": [
    {
      "description": "8760 system-level load profiles at the RS nodal level",
      "scheduled_start": "",
      "scheduled_end": "2023-06-30",
      "notes": ""
    }
  ]
}
```

Other relationship labels (`_contains`, `runs`, `requires`, `affiliated`) leave `metadata`
as `{}` — the field is additive and backward-compatible.

---

### 3. Config Submission — Handoff Edge Creation

Both `ConfigSubmitAPI` and `ConfigRecordCreateView` create handoff edges after model entities
are built for each project run. The logic is identical in both submission paths.

**Create (first submission):**

```python
for entry in run_schema.topology:
    EntityRelationship.objects.create(
        source=model_entities[entry.from_model],
        target=model_entities[entry.to_model],
        label='handoff',
        metadata={"handoffs": [h.model_dump() for h in entry.handoffs]},
        created_by=user,
    )
```

**Update (resubmission):** Delete all `handoff` edges whose source and target are among this
run's model entities, then recreate from the new topology:

```python
model_entity_ids = [e.pk for e in model_entities.values()]
EntityRelationship.objects.filter(
    source_id__in=model_entity_ids,
    target_id__in=model_entity_ids,
    label='handoff',
).delete()
# then recreate as above
```

This delete-and-recreate strategy keeps topology in sync with the config source of truth
without requiring a diff. Handoff edges are owned by the config submission — they are never
created or edited via the diagram UI (read-only in Phase 1).

---

### 4. Project Run Viewer — Django

**URL:** `GET /project/<project_pk>/runs/<run_pk>/`
**URL name:** `project_run_detail`
**View:** `pipes.project.views.ProjectRunDetailView`
**Template:** `project/project-run-detail.html`

The view extends `LoginRequiredMixin, TemplateView`:

- Fetches the project entity by `project_pk`
- RBAC: `user_has_role_on_object(request.user, project, min_level=1)`
- Fetches the run entity scoped under the project:
  `get_object_or_404(downstream(project).filter(kind='project_run'), pk=run_pk)`
- Resolves the canonical `DiagramRecord` for the run:
  `run_entity.anchored_diagrams.filter(view='pipeline').first()`
  The signal (ADR 0009 §2) already creates this record when the `project_run` entity is
  created — the view falls back to creating it inline only as a safety net.
- Context: `entity` (project), `run_entity`, `diagram`

The template mirrors `project-pipeline.html` exactly in layout:

```
┌─────────────────────────────┬───────────────────┐
│  ReactFlow canvas (65%)     │  Attribute panel  │
│  model nodes + handoff      │  (35%)            │
│  edges only                 │                   │
│                             │  Node selected:   │
│                             │  model metadata   │
│                             │                   │
│                             │  Edge selected:   │
│                             │  handoff list     │
└─────────────────────────────┴───────────────────┘
```

Left sidebar: `project-left-sidebar.html`. Project Run link wired to `project_run_list`;
active on both `project_run_list` and `project_run_detail`.
Breadcrumb: MyProject → Projects → Project(name) → Project Run(run_name).

On page load the attribute panel shows the project run's own metadata fields (passed from
the Django view via `json_script` and `data-run-name`). Clicking a model node replaces the
panel with that model's metadata. Clicking the canvas background restores the run metadata
(read-only; its Edit button opens the update page in a drawer, ADR 0031).

---

### 5. Project Run APIs

Both APIs live in `pipes/project/apis/`, consistent with the pipeline API placement.

#### `ProjectRunLoadAPI` — `GET /api/projectrun/<run_pk>/`

- Fetches `run_entity` by `run_pk`
- RBAC via parent project: `upstream(run_entity).filter(kind='project').first()`; check `min_level=1`
- Resolves diagram via `run_entity.anchored_diagrams.filter(view='pipeline').first()`
- **Nodes:** `downstream(run_entity).filter(kind='model')` only — no project, project_run, datasets, teams, tasks
- **Edges:** `EntityRelationship` rows where both source and target are in the model set and `label='handoff'`; edge `data` field includes `relationship.metadata`

Response shape (first visit):

```json
{
  "diagram_id": 15,
  "has_data": false,
  "nodes": [
    {
      "id": "42",
      "type": "model",
      "position": {"x": 0, "y": 0},
      "data": {"name": "dsgrid", "_kind_label": "Model", "type": "Capacity Expansion", "...": "..."}
    }
  ],
  "edges": [
    {
      "id": "7",
      "source": "42",
      "target": "55",
      "label": "handoff",
      "data": {
        "handoffs": [
          {"description": "8760 load profiles", "scheduled_start": "", "scheduled_end": "2023-06-30", "notes": ""}
        ]
      }
    }
  ]
}
```

`has_data=false` triggers elkjs auto-layout in the browser, followed by an immediate save.
`has_data=true` restores directly from `DiagramRecord.data`.

#### `ProjectRunSaveAPI` — `POST /api/projectrun/<run_pk>/save/`

- Same pattern as `PipelineSaveAPI`
- RBAC: Contributor (`min_level=2`) on parent project
- Saves full ReactFlow `toObject()` JSON to `DiagramRecord.data`

---

### 6. Frontend Architecture

Webpack entry point `projectRunPipeline` produces `static/bundles/projectRunPipeline.js`.
The bundle lives in `reactflow/src/project-run-pipeline/` and imports `ModelNode` and
`AttributePanel` from `reactflow/src/common/`.

**Webpack config:**

```js
entry: {
  reactflow:          './src/index.jsx',
  projectPipeline:    './src/project-pipeline/index.jsx',
  projectRunPipeline: './src/project-run-pipeline/index.jsx',
}
```

**Files:**

`reactflow/src/project-run-pipeline/index.jsx` — entry point, exports
`window.initProjectRunPipelineViewer(canvasEl, attrPanelEl, runMeta, toolbarEl, updateUrls)`.

`reactflow/src/project-run-pipeline/ProjectRunPipelineViewer.jsx` — root component:
- Registers only `{ model: ModelNode }` in `nodeTypes`
- `onNodeClick` → sets `selectedNode`, clears `selectedEdge`
- `onEdgeClick` → sets `selectedEdge`, clears `selectedNode`
- `onPaneClick` → clears both; panel reverts to run metadata default
- `runMeta` prop: project run metadata passed from Django template; rendered as the default panel content
  via a synthetic node `{ id: '__run__', type: 'project_run', ... }`
- ElkJS layout on `has_data=false`; Save button with unsaved-changes indicator
- Receives `updateUrls` (`{project_run: '/project/<pk>/runs/<run_pk>/update/', model:
  '/project/<pk>/models/__pk__/update/', model_run: '/project/<pk>/model-runs/__pk__/update/'}`, built with `{% url %}` in
  `project-run-detail.html`; only the `project_run` and `model` entries are reachable here (it passes no `dataset` or `task` entry), because this viewer renders
  model nodes only) as the last argument of `initProjectRunPipelineViewer` and forwards it to
  `AttributePanel`. The run metadata (`runMeta`, with `_entity_pk`) is held in viewer state; an applied update from the
  edit drawer replaces it, so the default run node and its header refresh in place

`reactflow/src/common/AttributePanel.jsx` — handles edge selection (shared by both viewer bundles):
- `selectedNode` set and `id !== '__run__'`: metadata display (the node's kind decides, below)
- `selectedNode` set and `id === '__run__'`: the structured field view of the project run from
  `GET /api/entity/<run_pk>/fields/` (ADR 0031), with an Edit button that opens the update page in a drawer
  (`EditDrawer.jsx`, `?embed=1`) when the response has `can_edit`
- `selectedNode` of kind `model` (the only node kind registered here): the structured field view from
  `GET /api/entity/<model_pk>/fields/` (ADR 0031), with an Edit button that opens `project_model_update` in the drawer
  (`updateUrls.model`, ADR 0033) when the response has `can_edit`
- `selectedEdge` set: renders `edge.data.handoffs` as a read-only table — columns: Description, Start, End, Notes
- Neither set: "Select a node or edge to view its details."

---

## URL Structure

```
# Web
GET  /project/<project_pk>/runs/<run_pk>/            → ProjectRunDetailView

# API
GET  /api/projectrun/<run_pk>/                       → ProjectRunLoadAPI
POST /api/projectrun/<run_pk>/save/                  → ProjectRunSaveAPI
```

---

## Model Change Summary

```python
# pipes/domain/models.py — EntityRelationship
metadata = models.JSONField(default=dict, blank=True)

# pipes/family/contrib/default/schemas/model.py — new classes
class ModelHandoff(BaseModel): ...
class ModelTopology(BaseModel): ...

# pipes/family/contrib/default/schemas/project_run.py — new field
topology: list[ModelTopology] = []
```

Migration: `pipes/domain/migrations/0002_entityrelationship_metadata.py`.

---

## Consequences

- `EntityRelationship.metadata` is a general-purpose extension point. Future relationship
  labels can carry structured data without further migrations.
- Topology is the config source of truth. Handoff edges are delete-and-recreated on every
  resubmission — no manual graph editing for topology in Phase 1.
- The project run diagram is a focused, read-only view of model coordination within one run.
  It is distinct from the Pipeline view (full DAG) in scope and interaction model.
- `AttributePanel` becomes edge-aware. The `PipelineViewer` passes `selectedEdge={null}` and
  is unaffected.
- The `view='pipeline'` slot on `DiagramRecord` is reused for project runs — consistent with
  ADR 0009's signal-driven auto-creation pattern. Each project_run has exactly one canonical
  diagram record.
- Phase 2 (edit mode: add/remove handoff edges via the UI) is explicitly deferred.

---

## Phase 1 Scope

- [x] `ModelHandoff` + `ModelTopology` schema classes
- [x] `topology` field on `ProjectRunSchema`
- [x] `EntityRelationship.metadata` JSONField + migration
- [x] Handoff edge creation in `ConfigSubmitAPI` + `ConfigRecordCreateView`
- [x] `ProjectRunDetailView` + template + URL
- [x] `ProjectRunLoadAPI` + `ProjectRunSaveAPI`
- [x] `ProjectRunViewer` React component + elkjs layout
- [x] `AttributePanel` extended for edge selection (handoff list display)

**Phase 2 (future ADR):**
- [ ] Inline handoff editing in the attribute panel
- [ ] Add/remove handoff edges via the diagram UI
- [ ] Cross-model validation in the validator (e.g. `from_model` must exist in the run)
- [ ] Project Run nav link wiring in left sidebar
