# ProjectRunDetailView Design

**Date:** 2026-06-15
**Status:** Approved

---

## Overview

Add a `ProjectRunDetailView` that shows a ReactFlow diagram of model nodes and their handoff edges for a specific project run, with an attribute panel on the right. The layout mirrors the existing Pipeline view. Handoffs between models are a new concept: they are stored as `EntityRelationship(label='handoff')` rows with a `metadata` JSONField carrying the handoff list.

This feature spans five areas:
1. Schema additions (`ModelHandoff`, `ModelTopology` in `model.py`; `topology` field in `ProjectRunSchemaV1`)
2. DB migration: `metadata` JSONField on `EntityRelationship`
3. Config submission: create `handoff` edges from `topology`
4. Django view, URL, template (`ProjectRunDetailView`)
5. New React bundle (`projectrun.js`): `ProjectRunViewer` + extended `AttributePanel`

---

## 1. Schema Changes

### `pipes/family/contrib/default/schemas/model.py`

Add two new Pydantic models (exported via `__all__`):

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

### `pipes/family/contrib/default/schemas/project_run.py`

Import and add `topology` field:

```python
from pipes.family.contrib.default.schemas.model import ModelTopology

class ProjectRunSchemaV1(BaseModel):
    ...
    topology: list[ModelTopology] = []
```

---

## 2. DB Migration: `EntityRelationship.metadata`

Add to `pipes/domain/models.py`:

```python
class EntityRelationship(models.Model):
    ...
    metadata = models.JSONField(default=dict, blank=True)
```

Generate and apply migration.

---

## 3. Config Submission

Both `pipes/config/apis/ConfigSubmitAPI.py` and `pipes/config/views/ConfigRecordCreateView.py` gain topology handling after model entities are created for each project_run.

**Create handoff edges:**

```python
for entry in run_schema.topology:
    from_model = model_entities[entry.from_model]
    to_model   = model_entities[entry.to_model]
    EntityRelationship.objects.create(
        source=from_model,
        target=to_model,
        label='handoff',
        metadata={"handoffs": [h.model_dump() for h in entry.handoffs]},
        created_by=user,
    )
```

**On resubmit (update mode):** delete existing handoff edges for this run's models before recreating:

```python
model_entity_ids = [e.pk for e in model_entities.values()]
EntityRelationship.objects.filter(
    source_id__in=model_entity_ids,
    target_id__in=model_entity_ids,
    label='handoff',
).delete()
```

---

## 4. Django: View, URL, Template

### View

**File:** `pipes/family/views/project/ProjectRunDetailView.py`

- `LoginRequiredMixin`, `TemplateView`
- `template_name = 'project/project-run-detail.html'`
- `get_context_data`:
  - Fetch project: `get_object_or_404(Entity, pk=self.kwargs['project_pk'])`
  - RBAC: `user_has_role_on_object(request.user, project, min_level=1)`
  - Fetch run: `get_object_or_404(downstream(project).filter(kind='project_run'), pk=self.kwargs['run_pk'])`
  - Resolve/create diagram: `run_entity.anchored_diagrams.filter(view='pipeline').first()` — the signal (ADR 0009) already creates this on `project_run` entity creation
  - Context: `entity` (project), `run_entity`, `diagram`

### URL

**File:** `pipes/family/urls.py`

```python
path("project/<int:project_pk>/runs/<int:run_pk>/",
     ProjectRunDetailView.as_view(), name="project_run_detail"),
path("api/projectrun/<int:run_pk>/",
     ProjectRunLoadAPI.as_view(), name="api_projectrun_load"),
path("api/projectrun/<int:run_pk>/save/",
     ProjectRunSaveAPI.as_view(), name="api_projectrun_save"),
```

### Template

**File:** `pipes/family/templates/project/project-run-detail.html`

- Extends `base.html`, includes `project-left-sidebar.html`
- Identical two-column layout as `project-pipeline.html` (65% canvas / 35% panel)
- Breadcrumb: MyProject → Projects → Project(name) → Project Run(run_name)
- Canvas `data-*` attributes: `data-load-url`, `data-save-url`, `data-csrf-token`
- Loads `static/bundles/projectrun.js`
- Calls `window.initProjectRunViewer(canvas, panel)`

---

## 5. APIs

### `ProjectRunLoadAPI` — `GET /api/projectrun/<run_pk>/`

**File:** `pipes/family/apis/ProjectRunLoadAPI.py`

- Fetch `run_entity` by `run_pk`
- RBAC via `upstream(run_entity).filter(kind='project').first()`, check `min_level=1`
- Resolve diagram via `run_entity.anchored_diagrams.filter(view='pipeline').first()`
- **Nodes:** `downstream(run_entity).filter(kind='model')` only
- **Edges:** `EntityRelationship` rows where both source and target are in the model set and `label='handoff'`; include `relationship.metadata` in edge response
- `has_data=True`: return stored `DiagramRecord.data` directly
- `has_data=False`: assemble nodes/edges from domain tables

Response edge shape:
```json
{
  "id": "7",
  "source": "42",
  "target": "55",
  "label": "handoff",
  "data": {"handoffs": [{"description": "...", "scheduled_end": "2023-06-30", ...}]}
}
```

### `ProjectRunSaveAPI` — `POST /api/projectrun/<run_pk>/save/`

**File:** `pipes/family/apis/ProjectRunSaveAPI.py`

- Same pattern as `PipelineSaveAPI`
- RBAC: Contributor (`min_level=2`) on parent project
- Saves full ReactFlow `toObject()` to `DiagramRecord.data`

---

## 6. Frontend

### Webpack

```js
entry: {
  reactflow:  './src/index.jsx',
  pipeline:   './src/pipeline/index.jsx',
  projectrun: './src/projectrun/index.jsx',
}
```

### New files

**`reactflow/src/projectrun/index.jsx`** — entry point, exports `window.initProjectRunViewer(canvasEl, panelEl)`

**`reactflow/src/projectrun/ProjectRunViewer.jsx`** — root component:
- Registers only `{ model: ModelNode }` in `nodeTypes`
- `onNodeClick` → sets `selectedNode`, clears `selectedEdge`
- `onEdgeClick` → sets `selectedEdge`, clears `selectedNode`
- Passes `selectedNode` and `selectedEdge` to `AttributePanel`
- ElkJS auto-layout on `has_data=false`, then saves via `POST /api/projectrun/<run_pk>/save/`
- Save button in canvas toolbar (same pattern as `PipelineViewer`)

### Modified file

**`reactflow/src/pipeline/AttributePanel.jsx`** — extended to handle both node and edge selection:

- `selectedNode` set: existing key/value metadata display with inline edit + Save (no change)
- `selectedEdge` set: renders `edge.data.handoffs` as a read-only table — columns: Description, Scheduled Start, Scheduled End, Notes
- Neither set: empty state text updated to "Select a node or edge to view its details."
- `PipelineViewer` passes `selectedEdge={null}` — no behaviour change for pipeline

---

## Files Changed

| Action | File |
|--------|------|
| Modify | `pipes/family/contrib/default/schemas/model.py` |
| Modify | `pipes/family/contrib/default/schemas/project_run.py` |
| Modify | `pipes/domain/models.py` |
| New migration | `pipes/domain/migrations/NNNN_entityrelationship_metadata.py` |
| Modify | `pipes/config/apis/ConfigSubmitAPI.py` |
| Modify | `pipes/config/views/ConfigRecordCreateView.py` |
| New | `pipes/family/views/project/ProjectRunDetailView.py` |
| Modify | `pipes/family/views/project/__init__.py` |
| Modify | `pipes/family/urls.py` |
| New | `pipes/family/templates/project/project-run-detail.html` |
| New | `pipes/family/apis/ProjectRunLoadAPI.py` |
| New | `pipes/family/apis/ProjectRunSaveAPI.py` |
| New | `reactflow/src/projectrun/index.jsx` |
| New | `reactflow/src/projectrun/ProjectRunViewer.jsx` |
| Modify | `reactflow/src/pipeline/AttributePanel.jsx` |
| Modify | `reactflow/webpack.config.js` |

---

## Out of Scope

- Linking the Project Run nav link in the left sidebar (deferred)
- Edit mode for the project run diagram (Phase 2, per ADR 0009)
- Handoff inline editing in the attribute panel (read-only for now)
- Validator changes for `topology` cross-model validation (e.g. `from_model` must exist in the run)
