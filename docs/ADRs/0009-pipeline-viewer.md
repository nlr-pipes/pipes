# ADR 0009 — Pipeline Viewer

**Date:** 2026-06-12
**Updated:** 2026-06-15, 2026-06-16, 2026-06-17, 2026-06-24, 2026-07-07, 2026-11-06, 2026-11-30, 2026-12-01
**Status:** Accepted

---

## Context

Every PIPES project needs a visual representation of its entity graph — the DAG of project
runs, models, model runs, datasets, and other downstream entities. This is the Pipeline view.

Pipeline is a core feature, not a bonus. Every project has exactly one canonical
`DiagramRecord`. This record is created automatically on project entity creation, regardless
of which intake path created the project (Config or Diagram editor). The Pipeline view always
opens this canonical record.

The `/myproject/diagrams/create/` editor is a separate authoring tool — it always opens an
empty canvas and creates a new project via drag-and-drop. When saved, the resulting project
entity becomes the anchor for that `DiagramRecord`, making it the canonical pipeline diagram
for that project.

This ADR documents:

1. The `anchor` + `view` pattern linking `DiagramRecord` to its root entity
2. Signal-driven auto-creation for both intake paths
3. The pipeline data API
4. The ReactFlow frontend: elkjs layout, per-kind node components, attribute panel
5. State persistence: auto-save layout, manual save for metadata edits
6. Phase 1 scope and Phase 2 (edit mode) placeholder

---

## Decision

### 1. Canonical DiagramRecord Per Entity via `anchor` + `view`

`DiagramRecord` uses a `ForeignKey` anchor and a `view` CharField to identify the canonical
pipeline diagram for a given entity — the same pattern as `ConfigRecord` (ADR 0005 §7):

```python
class DiagramRecord(models.Model):
    ...
    anchor = models.ForeignKey(
        'domain.Entity',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='anchored_diagrams',
    )
    view = models.CharField(max_length=50, null=True, blank=True, default=None)

    class Meta:
        unique_together = [('anchor', 'view')]
```

- `anchor` is the root entity this diagram is built from — set by the signal, never by the user.
- `view='pipeline'` identifies the canonical pipeline diagram. `unique_together` enforces
  exactly one pipeline diagram per entity at the DB level.
- `view=None` allows additional user-created diagrams on the same entity without constraint
  (PostgreSQL treats `NULL != NULL` in unique constraints).
- `anchor=None` for `DiagramRecord`s created via the standalone editor before their
  project entity exists. The signal sets `anchor` once the entity is created.

Access pattern:
```python
entity.anchored_diagrams.get(view='pipeline')   # canonical pipeline diagram
entity.anchored_diagrams.filter(view=None)      # untagged user diagrams
```

The `entities` M2M on `DiagramRecord` (from ADR 0004 §6) is retained unchanged — it tracks
the canvas scope (all entities currently on the canvas).

---

### 2. Auto-Creation via Signal

A `post_save` signal on `Entity` ensures the canonical pipeline `DiagramRecord` is always
created. The signal lives in `pipes/diagram/signals.py` and handles two paths:

**Config path** — project/project_run entity created by config submission:

```python
@receiver(post_save, sender=Entity)
def create_pipeline_diagram(sender, instance, created, **kwargs):
    if not created:
        return
    if instance.kind not in ('project', 'project_run'):
        return

    if not instance.anchored_diagrams.filter(view='pipeline').exists():
        DiagramRecord.objects.create(
            name=f"{instance.name} — Pipeline",
            family=instance.family,
            anchor=instance,
            view='pipeline',
            created_by=instance.created_by,
        )
```

**Diagram editor path** — project/project_run entity created by diagram editor save:

When the diagram editor creates a project entity, that entity is added to the editor's
`DiagramRecord.entities` M2M. The signal fires and adopts the existing `DiagramRecord`
as the canonical pipeline diagram rather than creating a new one:

```python
@receiver(post_save, sender=Entity)
def create_pipeline_diagram(sender, instance, created, **kwargs):
    if not created:
        return
    if instance.kind not in ('project', 'project_run'):
        return

    if not instance.anchored_diagrams.filter(view='pipeline').exists():
        existing = instance.diagrams.first()
        if existing:
            existing.anchor = instance
            existing.view = 'pipeline'
            existing.save(update_fields=['anchor', 'view'])
        else:
            DiagramRecord.objects.create(
                name=f"{instance.name} — Pipeline",
                family=instance.family,
                anchor=instance,
                view='pipeline',
                created_by=instance.created_by,
            )
```

This means the diagram editor's `DiagramRecord` and the Pipeline view always share the same
record — there is no duplication.

---

### 3. Pipeline View

**URL:** `GET /project/<pk>/pipeline/`
**View:** `pipes.project.views.ProjectPipelineView`
**Template:** `project/project-pipeline.html`
**URL name:** `entity_pipeline`

The view resolves `entity.anchored_diagrams.get(view='pipeline')` and passes its PK to
the template. If no `DiagramRecord` exists yet (race condition edge case only — the signal
covers all normal paths), the view creates one inline.

The template mounts the ReactFlow island into `#pipeline-canvas`, passing the
`DiagramRecord` PK and API URLs as `data-*` attributes:

```html
<div
  id="pipeline-canvas"
  data-diagram-id="{{ diagram.pk }}"
  data-load-url="{% url 'api_pipeline_load' entity.pk %}"
  data-layout-save-url="{% url 'api_pipeline_layout_save' entity.pk %}"
  data-metadata-save-url="{% url 'api_pipeline_metadata_save' %}"
></div>
<script>
  window.initPipelineViewer(
    document.getElementById('pipeline-canvas')
  );
</script>
```

**Layout:** The pipeline page uses a two-column split inside `{% block content %}`:

```
┌─────────────────────────────┬───────────────────┐
│  ReactFlow canvas (65%)     │  Attribute panel  │
│                             │  (35%)            │
│                             │                   │
│                             │  Always visible.  │
│                             │  Empty state when │
│                             │  no node selected.│
└─────────────────────────────┴───────────────────┘
```

The left sidebar remains `project-left-sidebar.html` with the Pipeline link active.

RBAC: Viewer (min_level=1) on the project entity.

---

### 4. Pipeline Data API

Three endpoints, all in `pipes/project/apis/`:

```
GET  /api/pipeline/<project_pk>/
     → If DiagramRecord.data is non-empty: return it directly for restore.
       If DiagramRecord.data is empty: assemble initial nodes/edges from
       downstream(project) domain tables and return them with has_data=false.
       Used on initial load.

POST /api/pipeline/<project_pk>/save/
     → Save full ReactFlow toObject() JSON to DiagramRecord.data.
       Body: { "nodes": [...], "edges": [...], "viewport": {...} }
       Used by auto-save after drag and on first elkjs layout completion.

POST /api/pipeline/metadata/<entity_pk>/
     → Save EntityVersion.metadata for a single entity.
       Body: { "metadata": {...} }
       Used by the attribute panel Save button.
       Returns updated metadata on success.
```

**GET response shape — first visit (`data` empty):**

```json
{
  "diagram_id": 12,
  "has_data": false,
  "nodes": [
    {
      "id": "42",
      "type": "project",
      "position": {"x": 0, "y": 0},
      "data": {
        "label": "Project",
        "name": "My Project",
        "_version": 1
      }
    }
  ],
  "edges": [
    {
      "id": "7",
      "source": "42",
      "target": "55",
      "label": "runs"
    }
  ]
}
```

**GET response shape — subsequent visits (`data` populated):**

```json
{
  "diagram_id": 12,
  "has_data": true,
  "nodes": [...],
  "edges": [...],
  "viewport": {"x": 0, "y": 0, "zoom": 1}
}
```

`has_data: false` tells the frontend to run elkjs auto-layout and immediately save the
full `toObject()` result via `POST /api/pipeline/<project_pk>/save/`.
`has_data: true` means `DiagramRecord.data` is populated — load directly into ReactFlow
via `setNodes` / `setEdges` / `setViewport`.

The API is in `pipes/project/apis/` because the data is driven by the project entity graph
and family membership, not the generic diagram editor.

RBAC: Viewer (min_level=1) on the project entity for GET; Contributor (min_level=2)
for POST layout save; Editor (min_level=3) for POST metadata save.

---

### 5. Frontend Architecture

Entry point: `reactflow/src/project-pipeline/index.jsx`
Root component: `reactflow/src/project-pipeline/ProjectPipelineViewer.jsx`

Webpack entry points:

```js
// webpack.config.js
entry: {
  reactflow:          './src/index.jsx',
  projectPipeline:    './src/project-pipeline/index.jsx',
  projectRunPipeline: './src/project-run-pipeline/index.jsx',
},
output: {
  filename: '[name].js',   // → reactflow.js, projectPipeline.js, projectRunPipeline.js
}
```

Django template `project-pipeline.html` loads `projectPipeline.js` and calls
`window.initProjectPipelineViewer(canvasEl, attrPanelEl, toolbarEl, projectMeta, updateUrls)`.

**Shared code** lives in `reactflow/src/common/`:
- `AttributePanel.jsx` — node + edge selection panel
- `layout.js` — `ELK_OPTIONS`, `ARROW_MARKER`, `EDGE_DEFAULTS`, `applyElkLayout`
- `nodes/` — `BaseNode.jsx` + all per-kind wrappers (`ProjectNode`, `ProjectRunNode`, `ModelNode`, `ModelRunNode`, `DatasetNode`, `TeamNode`, `TaskNode`)

Both viewer bundles import from `../common/` — neither cross-imports the other.

**Component tree:**

```
ProjectPipelineViewer
├── ReactFlow (canvas)
│   ├── common/nodes/ProjectNode.jsx
│   ├── common/nodes/ProjectRunNode.jsx
│   ├── common/nodes/ModelNode.jsx
│   ├── common/nodes/ModelRunNode.jsx
│   ├── common/nodes/DatasetNode.jsx
│   ├── common/nodes/TeamNode.jsx
│   └── common/nodes/TaskNode.jsx
└── common/AttributePanel.jsx
```

---

### 6. Per-Kind Node Components

Each entity kind has a dedicated node component. Phase 1 nodes are intentionally simple —
kind label + name, with a kind-specific color header using the project's theme palette.

| Kind | Header color | Icon |
|---|---|---|
| `project` | Blue `#0079C2` | `fa-diagram-project` |
| `project_run` | Green `#7DA544` | `fa-rotate` |
| `model` | Bright blue `#00A3E4` | `fa-cube` |
| `model_run` | Bright green `#9ECE42` | `fa-play` |
| `dataset` | Orange `#EE9521` | `fa-database` |
| `team` | Dark gray `#626D72` | `fa-users` |
| `task` | Yellow `#FFC423` | `fa-list-check` |

All nodes share `BaseNode.jsx` — a 140×140px square with a colored header (centered icon +
kind label in uppercase) and the entity name centered in the body. Handles: one 2×2px dot
per border edge (top, bottom, left, right), centered. Selected node: blue border + shadow.
Edges use bezier (`type: 'default'`), light gray (`#adb5bd`), `strokeWidth: 1`, closed
arrowhead 8×8px. Edge labels are suppressed by default (set to empty string).

The ReactFlow `nodeTypes` map registers all seven kinds:

```jsx
const nodeTypes = {
  project:     ProjectNode,
  project_run: ProjectRunNode,
  model:       ModelNode,
  model_run:   ModelRunNode,
  dataset:     DatasetNode,
  team:        TeamNode,
  task:        TaskNode,
};
```

---

### 7. ElkJS Auto-Layout

`elkjs` computes the initial DAG layout when `has_data: false`. It runs in the browser
on first load and populates node positions. The result is not saved automatically —
the user saves explicitly via the Save button (see §8).

Layout options:

```js
const ELK_OPTIONS = {
  'elk.algorithm': 'layered',
  'elk.direction': 'DOWN',
  'elk.layered.spacing.nodeNodeBetweenLayers': '80',
  'elk.spacing.nodeNode': '40',
};
```

`TOP → DOWN` direction matches the natural data flow: project → project_run → model →
model_run → dataset. ElkJS is added as a dependency:

```json
"dependencies": {
  "elkjs": "^0.9.0",
  "web-worker": "^1.3.0"
}
```

`web-worker` is required by elkjs for non-blocking layout computation.

---

### 8. Save Diagram State

A **Save** button in the canvas toolbar saves the full ReactFlow state to
`POST /api/pipeline/<project_pk>/save/` using `useReactFlow().toObject()`.

```jsx
const { toObject } = useReactFlow();

const handleSave = async () => {
  await fetch(saveUrl, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
    body: JSON.stringify(toObject()),
  });
};
```

The button is in the canvas toolbar (top-left). An "unsaved changes" indicator (dot on
the button) appears after any node drag or edge interaction. Saves are explicit — no
auto-save. The save strategy (auto-save vs. manual) may be revisited in a future ADR.

---

### 9. Attribute Panel

`AttributePanel.jsx` is always visible in the right 35% column. Both the project pipeline
viewer and the project-run pipeline viewer default to showing the root entity's metadata
on open; selecting a node or edge replaces that content; clicking the empty canvas reverts
to the root entity's metadata.

States:

**Default (nothing selected) — project pipeline:**

```
┌─────────────────────┐
│ Project             │
│ My Project          │
├─────────────────────┤
│ field_1   value     │
│ field_2   value     │
│  ...                │
└─────────────────────┘
```

**Default (nothing selected) — project-run pipeline:**

```
┌─────────────────────┐
│ Project Run         │
│ Run Name            │
├─────────────────────┤
│ field_1   value     │
│  ...                │
└─────────────────────┘
```

**Node selected:**

```
┌─────────────────────┐
│ [kind label]        │
│ Entity Name         │
├─────────────────────┤
│ field_1   value     │
│ field_2   value     │
│ field_3   value     │
│  ...                │
├─────────────────────┤
│          [Save]     │
└─────────────────────┘
```

**Edge selected (project-run pipeline):**

Shows the `HandoffPanel` — a table of all handoffs on that edge (description, start, end, notes).

Content:
- Header: kind label (e.g. `Model`) + entity name as title
- Body: generic key-value table of all `EntityVersion.metadata` fields. Keys displayed as
  human-readable labels (snake_case → Title Case). Values rendered as strings; booleans
  as Yes/No badges; arrays as comma-separated.
- Footer: **Save** button (blue `#0079C2`). Clicking saves metadata via
  `POST /api/pipeline/metadata/<entity_pk>/`. Save button is disabled when no fields
  have been changed. Save button is hidden for the root-entity default node (id `__project__`
  or `__run__`) since those are display-only in the panel.

The panel is read-only in display; individual fields become editable on click (inline edit).
Saving writes to `EntityVersion.metadata` directly (mutates current version — no new
`EntityVersion` row is created on panel save, per ADR 0004 §3).

**Implementation:** Both viewer components receive the root entity metadata from the Django
template via `json_script` + inline `<script>` parse, then pass it as `projectMeta` /
`runMeta`. A synthetic `defaultNode` is constructed from this data (id `__project__` or
`__run__`); it is passed as `selectedNode` when no real node is selected. Edge clicks
set `selectedEdge` and clear `selectedNode`; pane clicks clear both, reverting to the
default node. The root metadata (`projectMeta` / `runMeta`, with its `_entity_pk`) is held in
viewer state, so an applied update from the edit drawer refreshes the default node in place.

**Structured view and edit drawer (ADR 0031):** for the kinds that have an update page
(`project`, `project_run`, `team`, `model`, `model_run`, `dataset`, `task`; ADR 0030, ADR 0032, ADR 0033, ADR 0034, ADR 0035, ADR 0036) the panel fetches the schema-ordered field descriptors
from `GET /api/entity/<pk>/fields/` and renders them with `FieldsView.jsx`: an Overview block
of scalar fields, then one collapsible section per remaining field (group, rows table, list,
dict, json). Its Edit button, shown only when the descriptor response has `can_edit`, opens
`EditDrawer.jsx`, a right-hand drawer whose iframe hosts the update page with `?embed=1`; an
Apply there posts an `applied` message and the panel, the canvas node and the root node
refresh without a page reload. The Django template passes the update URL templates per kind
to `initProjectPipelineViewer` as `updateUrls`. A node of a kind without an update page
shows a read-only view that expands nested objects and lists of objects, and
edits through the inline `RecursiveFieldEditor` (ADR 0015). Pure panel logic lives in
`reactflow/src/common/panelLogic.js`, tested by `npm test` in `reactflow/tests/`.

---

### 10. Phase 1 Scope

Phase 1 (this ADR) covers:

- [x] Canonical `DiagramRecord` per project/project_run via signal
- [x] `DiagramRecord.anchor` ForeignKey + `view='pipeline'` + `unique_together`
- [x] Pipeline page layout (canvas + attribute panel)
- [x] Load API: `GET /api/pipeline/<project_pk>/`
- [x] Save API: `POST /api/pipeline/<project_pk>/save/`
- [x] Metadata save API: `POST /api/pipeline/metadata/<entity_pk>/`
- [x] ElkJS auto-layout on first visit
- [x] Auto-save layout on drag
- [x] Per-kind node components (label + name)
- [x] Attribute panel: generic key-value metadata display + inline edit + Save

**Phase 2 (future ADR) — Edit Mode:**

- [ ] Toggle between View mode and Edit mode in the canvas toolbar
- [ ] In Edit mode: drag new node kinds from a palette onto the canvas
- [ ] Drawing a new edge between nodes creates an `EntityRelationship`
- [ ] Deleting a node from the canvas deletes the `Entity` (with PROTECT checks)
- [ ] DAG cycle prevention check before allowing new edges

Phase 2 is deliberately deferred. The pipeline viewer in Phase 1 is read-only for the
entity graph — only layout positions and metadata field values are writable.

---

## URL Structure

```
# Web
GET  /project/<pk>/pipeline/                    → ProjectPipelineView

# API (in pipes/project/apis/)
GET  /api/pipeline/<project_pk>/                → Load nodes + edges + layout
POST /api/pipeline/<project_pk>/save/            → Save full ReactFlow toObject() JSON
POST /api/pipeline/metadata/<entity_pk>/        → Save entity metadata
```

---

## Model Change Summary

Both `DiagramRecord` and `ConfigRecord` gain two fields and a `unique_together` constraint
(migrations required):

```python
# DiagramRecord (pipes/diagram/models.py)
family = models.CharField(max_length=100)          # required, no default
data   = models.JSONField(default=dict, blank=True) # full ReactFlow toObject() JSON
anchor = models.ForeignKey(
    'domain.Entity',
    null=True, blank=True,
    on_delete=models.SET_NULL,
    related_name='anchored_diagrams',
)
view = models.CharField(max_length=50, null=True, blank=True, default=None)

class Meta:
    unique_together = [('anchor', 'view')]

# ConfigRecord (pipes/config/models.py)
family = models.CharField(max_length=100)          # required, no default
anchor = models.ForeignKey(
    'domain.Entity',
    null=True, blank=True,
    on_delete=models.SET_NULL,
    related_name='anchored_configs',
)
view = models.CharField(max_length=50, null=True, blank=True, default=None)

class Meta:
    unique_together = [('anchor', 'view')]
```

---

## Consequences

- Every project and project_run entity has exactly one canonical `DiagramRecord` reachable
  via `entity.anchored_diagrams.get(view='pipeline')`. `unique_together` enforces this at
  the DB level.
- Both `ConfigRecord` and `DiagramRecord` use the same `anchor` + `view` pattern —
  consistent across both intake paths. `view=None` permits unlimited untagged records
  per anchor; `view='pipeline'` / `view='primary'` identify the canonical records.
- The signal in `pipes/diagram/signals.py` fires on `Entity` creation for `kind='project'`
  and `kind='project_run'` only. Other kinds do not get a pipeline diagram.
- The diagram editor (`/myproject/diagrams/create/`) always opens an empty canvas and creates
  a new `DiagramRecord`. On save, the signal adopts that `DiagramRecord` as the canonical
  pipeline diagram by setting `anchor=entity` and `view='pipeline'`.
- The pipeline page layout is two-column: ReactFlow canvas (65%) + Attribute panel (35%).
  The attribute panel is always visible.
- ElkJS computes the initial layout in-browser when `has_data: false`. Positions are
  not saved automatically — the user saves explicitly via the Save button in the canvas
  toolbar. Once saved, subsequent visits restore directly from `DiagramRecord.data`
  without recomputing layout.
- Diagram state saves on explicit Save button click (canvas toolbar). An unsaved-changes
  indicator appears after any drag or interaction. Metadata edits in the attribute panel
  also save on explicit Save button click. Auto-save strategy is deferred to a future ADR.
- `pipes/project/apis/` owns the pipeline API — not `pipes/diagram/apis/` — because the
  data is driven by the project entity graph.
- A second Webpack entry point (`pipeline.js`) is added. Only the pipeline page loads it.
- Phase 2 (edit mode: add/remove nodes and edges) is explicitly deferred to a future ADR.
