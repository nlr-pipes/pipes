# ReactFlow Shared Components Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move all shared ReactFlow components and utilities into `src/common/` so neither viewer bundle imports from the other's directory.

**Architecture:** Create `src/common/nodes/` for all node components, `src/common/AttributePanel.jsx` for the attribute panel, and `src/common/layout.js` for shared ELK layout constants and the `applyElkLayout` function. Both viewer files are then updated to import from `../common/` instead of cross-importing or duplicating code.

**Tech Stack:** React 19, @xyflow/react, elkjs, Webpack 5

## Global Constraints

- Pure structural refactor — no logic, behavior, or API changes of any kind
- No webpack config changes — entry points stay as `projectPipeline` and `projectRunPipeline`
- All node files move to `src/common/nodes/` — `src/project-pipeline/nodes/` is deleted entirely
- Do NOT run `npm install` or change `package.json`

---

### Task 1: Create `src/common/layout.js`

**Files:**
- Create: `reactflow/src/common/layout.js`

**Interfaces:**
- Produces: `ELK_OPTIONS`, `ARROW_MARKER`, `EDGE_DEFAULTS` (named exports), `applyElkLayout(nodes, edges)` async function

- [ ] **Step 1: Create the file with extracted shared constants and function**

Create `reactflow/src/common/layout.js` with exactly this content (extracted verbatim from both viewer files — they are identical):

```js
import ELK from 'elkjs/lib/elk.bundled.js';

export const ELK_OPTIONS = {
  'elk.algorithm': 'layered',
  'elk.direction': 'DOWN',
  'elk.layered.spacing.nodeNodeBetweenLayers': '80',
  'elk.spacing.nodeNode': '50',
};

export const ARROW_MARKER = { type: 'arrowclosed', width: 8, height: 8, color: '#adb5bd' };

export const EDGE_DEFAULTS = {
  type: 'default',
  markerEnd: ARROW_MARKER,
  style: { stroke: '#adb5bd', strokeWidth: 1 },
  label: '',
  labelStyle: { fontSize: '0.55rem', fill: '#6c757d' },
  labelBgStyle: { fill: '#fff', fillOpacity: 0.85 },
};

export async function applyElkLayout(nodes, edges) {
  const elk = new ELK();
  const graph = {
    id: 'root',
    layoutOptions: ELK_OPTIONS,
    children: nodes.map(n => ({ id: n.id, width: 140, height: 140 })),
    edges: edges.map(e => ({ id: e.id, sources: [e.source], targets: [e.target] })),
  };
  const layout = await elk.layout(graph);
  return nodes.map(n => {
    const pos = layout.children.find(c => c.id === n.id);
    return { ...n, position: { x: pos.x, y: pos.y } };
  });
}
```

- [ ] **Step 2: Verify the file exists**

```bash
cat reactflow/src/common/layout.js
```
Expected: file contents printed with no errors.

- [ ] **Step 3: Commit**

```bash
git add reactflow/src/common/layout.js
git commit -m "refactor: extract shared ELK layout utilities to src/common/layout.js"
```

---

### Task 2: Move `AttributePanel.jsx` to `src/common/`

**Files:**
- Create: `reactflow/src/common/AttributePanel.jsx` (content identical to current file)
- Delete: `reactflow/src/project-pipeline/AttributePanel.jsx`

**Interfaces:**
- Consumes: nothing from other tasks
- Produces: `AttributePanel` default export — props: `{ selectedNode, selectedEdge, saveUrl, csrfToken }`

- [ ] **Step 1: Copy `AttributePanel.jsx` to `src/common/`**

Create `reactflow/src/common/AttributePanel.jsx` with exactly this content (no changes to the code):

```jsx
import React, { useState, useEffect } from 'react';

function toLabel(key) {
  return key.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

function renderValue(value) {
  if (value === null || value === undefined) {
    return <span className="text-muted">—</span>;
  }
  if (typeof value === 'boolean') {
    return (
      <span className="badge" style={{ background: value ? '#7DA544' : '#626D72', color: '#fff' }}>
        {value ? 'Yes' : 'No'}
      </span>
    );
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-muted">—</span>;
    return (
      <ul className="mb-0" style={{ fontSize: '0.78rem', paddingLeft: '1rem', listStylePosition: 'inside' }}>
        {value.map((item, i) => (
          <li key={i} style={{ paddingTop: '1px', paddingBottom: '1px' }}>{renderValue(item)}</li>
        ))}
      </ul>
    );
  }
  if (typeof value === 'object') {
    const entries = Object.entries(value);
    if (entries.length === 0) return <span className="text-muted">—</span>;
    return (
      <div style={{
        background: '#fff',
        border: '1px solid #e9ecef',
        borderRadius: '4px',
        padding: '4px 6px',
        fontSize: '0.75rem',
      }}>
        {entries.map(([k, v]) => (
          <div key={k} style={{ display: 'flex', gap: '6px', padding: '1px 0' }}>
            <span className="text-muted" style={{ whiteSpace: 'nowrap', minWidth: '35%', flexShrink: 0 }}>
              {toLabel(k)}
            </span>
            <span style={{ wordBreak: 'break-word' }}>{renderValue(v)}</span>
          </div>
        ))}
      </div>
    );
  }
  if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}(T|$)/.test(value)) {
    return value.slice(0, 10);
  }
  return String(value);
}

function HandoffPanel({ edge }) {
  const handoffs = edge.data?.handoffs || [];

  return (
    <div className="d-flex flex-column h-100">
      <div className="p-3 border-bottom" style={{ background: '#f8f9fa' }}>
        <div className="small text-muted text-uppercase fw-semibold" style={{ fontSize: '0.65rem', letterSpacing: '0.05em' }}>
          Handoff
        </div>
        <div className="fw-semibold" style={{ fontSize: '0.85rem' }}>
          {handoffs.length} handoff{handoffs.length !== 1 ? 's' : ''}
        </div>
      </div>

      <div className="flex-grow-1 overflow-auto p-3">
        {handoffs.length === 0 ? (
          <p className="text-muted small">No handoffs defined for this edge.</p>
        ) : (
          <table className="table table-sm table-striped mb-0">
            <thead>
              <tr>
                <th className="small">Description</th>
                <th className="small" style={{ whiteSpace: 'nowrap' }}>Start</th>
                <th className="small" style={{ whiteSpace: 'nowrap' }}>End</th>
                <th className="small">Notes</th>
              </tr>
            </thead>
            <tbody>
              {handoffs.map((h, i) => (
                <tr key={i}>
                  <td className="small">{h.description || '—'}</td>
                  <td className="small text-muted" style={{ whiteSpace: 'nowrap' }}>
                    {h.scheduled_start ? h.scheduled_start.slice(0, 10) : '—'}
                  </td>
                  <td className="small text-muted" style={{ whiteSpace: 'nowrap' }}>
                    {h.scheduled_end ? h.scheduled_end.slice(0, 10) : '—'}
                  </td>
                  <td className="small text-muted">{h.notes || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

export default function AttributePanel({ selectedNode, selectedEdge, saveUrl, csrfToken }) {
  const [editedMetadata, setEditedMetadata] = useState({});
  const [isDirty, setIsDirty] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (selectedNode) {
      setEditedMetadata({ ...selectedNode.data });
      setIsDirty(false);
    }
  }, [selectedNode?.id]);

  const handleChange = (key, value) => {
    setEditedMetadata(prev => ({ ...prev, [key]: value }));
    setIsDirty(true);
  };

  const handleSave = async () => {
    setSaving(true);
    await fetch(saveUrl.replace('__entity_pk__', selectedNode.id), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': csrfToken,
      },
      body: JSON.stringify({ metadata: editedMetadata }),
    });
    setSaving(false);
    setIsDirty(false);
  };

  if (selectedEdge) {
    return <HandoffPanel edge={selectedEdge} />;
  }

  if (!selectedNode) {
    return (
      <div className="p-4 text-muted small d-flex align-items-center justify-content-center h-100">
        <div className="text-center">
          <i className="fa-solid fa-arrow-pointer fa-2x mb-2 d-block" style={{ color: '#D1D5D8' }} />
          Select a node or edge to view its details.
        </div>
      </div>
    );
  }

  const { _kind_label, _version, name, ...displayFields } = selectedNode.data;

  return (
    <div className="d-flex flex-column h-100">
      <div className="p-3 border-bottom" style={{ background: '#f8f9fa' }}>
        <div className="small text-muted text-uppercase fw-semibold" style={{ fontSize: '0.65rem', letterSpacing: '0.05em' }}>
          {_kind_label || selectedNode.type}
        </div>
        <div className="fw-semibold">{name}</div>
      </div>

      <div className="flex-grow-1 overflow-auto p-3">
        <table className="table table-sm table-striped mb-0">
          <tbody>
            {Object.entries(displayFields).map(([key, value]) => (
              <tr key={key}>
                <td className="text-muted small" style={{ whiteSpace: 'nowrap', width: '28%', verticalAlign: 'top' }}>
                  {toLabel(key)}
                </td>
                <td className="small" style={{ verticalAlign: 'top' }}>
                  {typeof value === 'string' || typeof value === 'number' ? (() => {
                    const displayVal = typeof editedMetadata[key] === 'string' && /^\d{4}-\d{2}-\d{2}T/.test(editedMetadata[key])
                      ? editedMetadata[key].slice(0, 10)
                      : (editedMetadata[key] ?? '');
                    const isLong = typeof displayVal === 'string' && displayVal.length > 60;
                    return isLong ? (
                      <textarea
                        className="form-control form-control-sm"
                        rows={Math.min(6, Math.ceil(displayVal.length / 60))}
                        value={displayVal}
                        onChange={e => handleChange(key, e.target.value)}
                        style={{ resize: 'vertical' }}
                      />
                    ) : (
                      <input
                        type="text"
                        className="form-control form-control-sm"
                        value={displayVal}
                        onChange={e => handleChange(key, e.target.value)}
                      />
                    );
                  })() : (
                    renderValue(value)
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {selectedNode.id !== '__run__' && (
        <div className="p-3 border-top">
          <button
            className="btn btn-sm w-100"
            style={{ background: '#0079C2', color: '#fff' }}
            onClick={handleSave}
            disabled={!isDirty || saving}
          >
            {saving ? 'Saving…' : isDirty ? '● Save' : 'Save'}
          </button>
        </div>
      )}
    </div>
  );
}
```

- [ ] **Step 2: Delete the old file**

```bash
git rm reactflow/src/project-pipeline/AttributePanel.jsx
```

- [ ] **Step 3: Commit**

```bash
git add reactflow/src/common/AttributePanel.jsx
git commit -m "refactor: move AttributePanel to src/common/"
```

---

### Task 3: Move all node files to `src/common/nodes/`

**Files:**
- Create: `reactflow/src/common/nodes/BaseNode.jsx`
- Create: `reactflow/src/common/nodes/DatasetNode.jsx`
- Create: `reactflow/src/common/nodes/ModelNode.jsx`
- Create: `reactflow/src/common/nodes/ModelRunNode.jsx`
- Create: `reactflow/src/common/nodes/ProjectNode.jsx`
- Create: `reactflow/src/common/nodes/ProjectRunNode.jsx`
- Create: `reactflow/src/common/nodes/TaskNode.jsx`
- Create: `reactflow/src/common/nodes/TeamNode.jsx`
- Delete: `reactflow/src/project-pipeline/nodes/` (entire directory)

**Interfaces:**
- Consumes: `BaseNode` default export from `./BaseNode` (within the same `common/nodes/` directory)
- Produces: all node default exports with props `{ data, selected }`

- [ ] **Step 1: Create `src/common/nodes/BaseNode.jsx`**

```jsx
import React from 'react';
import { Handle, Position } from '@xyflow/react';

const NODE_SIZE = 140;

const handleStyle = {
  width: 2,
  height: 2,
  minWidth: 2,
  minHeight: 2,
  background: '#adb5bd',
  border: 'none',
  borderRadius: '50%',
};

export default function BaseNode({ data, selected, color, icon, label }) {
  return (
    <div style={{
      width: NODE_SIZE,
      height: NODE_SIZE,
      background: '#fff',
      border: `1.5px solid ${selected ? '#0079C2' : '#dee2e6'}`,
      borderRadius: 6,
      boxShadow: selected ? '0 0 0 2px rgba(0,121,194,0.25)' : '0 1px 3px rgba(0,0,0,0.10)',
      display: 'flex',
      flexDirection: 'column',
      overflow: 'hidden',
    }}>
      <Handle type="target" position={Position.Top}    style={handleStyle} />
      <Handle type="source" position={Position.Bottom} style={handleStyle} />
      <Handle type="target" position={Position.Left}   style={handleStyle} />
      <Handle type="source" position={Position.Right}  style={handleStyle} />

      <div style={{
        background: color,
        color: '#fff',
        padding: '5px 8px',
        fontSize: '0.55rem',
        fontWeight: 600,
        letterSpacing: '0.03em',
        textTransform: 'uppercase',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        gap: 5,
        flexShrink: 0,
      }}>
        <i className={icon} style={{ fontSize: '0.6rem' }} />
        {label}
      </div>

      <div style={{
        flex: 1,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '4px 8px',
        fontSize: '0.58rem',
        fontWeight: 400,
        color: '#343a40',
        textAlign: 'center',
        wordBreak: 'break-word',
        lineHeight: 1.35,
      }}>
        {data.name}
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Create the seven kind-specific node files**

Create `reactflow/src/common/nodes/DatasetNode.jsx`:
```jsx
import React from 'react';
import BaseNode from './BaseNode';

export default function DatasetNode({ data, selected }) {
  return <BaseNode data={data} selected={selected} color="#EE9521" icon="fa-solid fa-database" label="Dataset" />;
}
```

Create `reactflow/src/common/nodes/ModelNode.jsx`:
```jsx
import React from 'react';
import BaseNode from './BaseNode';

export default function ModelNode({ data, selected }) {
  return <BaseNode data={data} selected={selected} color="#00A3E4" icon="fa-solid fa-cube" label="Model" />;
}
```

Create `reactflow/src/common/nodes/ModelRunNode.jsx`:
```jsx
import React from 'react';
import BaseNode from './BaseNode';

export default function ModelRunNode({ data, selected }) {
  return <BaseNode data={data} selected={selected} color="#9ECE42" icon="fa-solid fa-play" label="Model Run" />;
}
```

Create `reactflow/src/common/nodes/ProjectNode.jsx`:
```jsx
import React from 'react';
import BaseNode from './BaseNode';

export default function ProjectNode({ data, selected }) {
  return <BaseNode data={data} selected={selected} color="#0079C2" icon="fa-solid fa-diagram-project" label="Project" />;
}
```

Create `reactflow/src/common/nodes/ProjectRunNode.jsx`:
```jsx
import React from 'react';
import BaseNode from './BaseNode';

export default function ProjectRunNode({ data, selected }) {
  return <BaseNode data={data} selected={selected} color="#7DA544" icon="fa-solid fa-bars-progress" label="Project Run" />;
}
```

Create `reactflow/src/common/nodes/TaskNode.jsx`:
```jsx
import React from 'react';
import BaseNode from './BaseNode';

export default function TaskNode({ data, selected }) {
  return <BaseNode data={data} selected={selected} color="#FFC423" icon="fa-solid fa-list-check" label="Task" />;
}
```

Create `reactflow/src/common/nodes/TeamNode.jsx`:
```jsx
import React from 'react';
import BaseNode from './BaseNode';

export default function TeamNode({ data, selected }) {
  return <BaseNode data={data} selected={selected} color="#626D72" icon="fa-solid fa-users" label="Team" />;
}
```

- [ ] **Step 3: Delete the old nodes directory**

```bash
git rm -r reactflow/src/project-pipeline/nodes/
```

- [ ] **Step 4: Commit**

```bash
git add reactflow/src/common/nodes/
git commit -m "refactor: move all node components to src/common/nodes/"
```

---

### Task 4: Update `ProjectPipelineViewer.jsx` imports

**Files:**
- Modify: `reactflow/src/project-pipeline/ProjectPipelineViewer.jsx`

**Interfaces:**
- Consumes: `applyElkLayout`, `ARROW_MARKER`, `EDGE_DEFAULTS` from `../common/layout`; all node components from `../common/nodes/`; `AttributePanel` from `../common/AttributePanel`

- [ ] **Step 1: Replace the entire file with updated imports and remove duplicated code**

Replace `reactflow/src/project-pipeline/ProjectPipelineViewer.jsx` with:

```jsx
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  useNodesState,
  useEdgesState,
  useReactFlow,
  ReactFlowProvider,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';

import { EDGE_DEFAULTS, applyElkLayout } from '../common/layout';
import ProjectNode from '../common/nodes/ProjectNode';
import ProjectRunNode from '../common/nodes/ProjectRunNode';
import ModelNode from '../common/nodes/ModelNode';
import ModelRunNode from '../common/nodes/ModelRunNode';
import DatasetNode from '../common/nodes/DatasetNode';
import TeamNode from '../common/nodes/TeamNode';
import TaskNode from '../common/nodes/TaskNode';
import AttributePanel from '../common/AttributePanel';

const nodeTypes = {
  project: ProjectNode,
  project_run: ProjectRunNode,
  model: ModelNode,
  model_run: ModelRunNode,
  dataset: DatasetNode,
  team: TeamNode,
  task: TaskNode,
};

function ProjectPipelineViewerInner({ loadUrl, saveUrl, csrfToken, attrPanelEl }) {
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [selectedNode, setSelectedNode] = useState(null);
  const [isDirty, setIsDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const attrRootRef = useRef(null);
  const { toObject, setViewport } = useReactFlow();

  useEffect(() => {
    fetch(loadUrl, { credentials: 'same-origin' })
      .then(r => r.json())
      .then(async data => {
        const decorateEdges = edges => edges.map(e => ({ ...EDGE_DEFAULTS, ...e }));
        if (data.has_data) {
          setNodes(data.nodes || []);
          setEdges(decorateEdges(data.edges || []));
          if (data.viewport) setViewport(data.viewport);
        } else {
          const laid = await applyElkLayout(data.nodes || [], data.edges || []);
          setNodes(laid);
          setEdges(decorateEdges(data.edges || []));
        }
      });
  }, [loadUrl]);

  const onNodeClick = useCallback((_, node) => {
    setSelectedNode(node);
  }, []);

  const onPaneClick = useCallback(() => {
    setSelectedNode(null);
  }, []);

  const handleNodesChange = useCallback((changes) => {
    onNodesChange(changes);
    const hasDrag = changes.some(c => c.type === 'position' && c.dragging === false);
    if (hasDrag) setIsDirty(true);
  }, [onNodesChange]);

  const handleSave = async () => {
    setSaving(true);
    await fetch(saveUrl, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
      body: JSON.stringify(toObject()),
    });
    setSaving(false);
    setIsDirty(false);
  };

  const metadataSaveUrl = saveUrl.replace('/save/', '/metadata/__entity_pk__/');

  const panel = (
    <AttributePanel
      selectedNode={selectedNode}
      saveUrl={metadataSaveUrl}
      csrfToken={csrfToken}
    />
  );

  useEffect(() => {
    if (!attrPanelEl) return;
    if (!attrRootRef.current) {
      attrRootRef.current = createRoot(attrPanelEl);
    }
    attrRootRef.current.render(panel);
  }, [selectedNode, attrPanelEl]);

  return (
    <div style={{ width: '100%', height: '100%', position: 'relative' }}>
      <div style={{
        position: 'absolute', top: 10, left: 10, zIndex: 10,
        display: 'flex', gap: '8px', alignItems: 'center',
      }}>
        <button
          className="btn btn-sm"
          style={{ background: '#0079C2', color: '#fff', minWidth: '80px' }}
          onClick={handleSave}
          disabled={!isDirty || saving}
        >
          {saving ? 'Saving…' : isDirty ? '● Save' : 'Save'}
        </button>
      </div>

      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodesChange={handleNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeClick={onNodeClick}
        onPaneClick={onPaneClick}
        fitView
      >
        <Controls />
        <MiniMap />
        <Background variant="dots" gap={12} size={1} />
      </ReactFlow>
    </div>
  );
}

export default function ProjectPipelineViewer({ canvasEl, attrPanelEl }) {
  const loadUrl = canvasEl.dataset.loadUrl;
  const saveUrl = canvasEl.dataset.saveUrl;
  const csrfToken = canvasEl.dataset.csrfToken;

  return (
    <ReactFlowProvider>
      <ProjectPipelineViewerInner
        loadUrl={loadUrl}
        saveUrl={saveUrl}
        csrfToken={csrfToken}
        attrPanelEl={attrPanelEl}
      />
    </ReactFlowProvider>
  );
}
```

- [ ] **Step 2: Verify no references to old paths remain**

```bash
grep -n 'project-pipeline/nodes\|project-pipeline/AttributePanel\|ELK_OPTIONS\|ARROW_MARKER\|applyElkLayout\|new ELK' reactflow/src/project-pipeline/ProjectPipelineViewer.jsx
```
Expected: no output (no matches).

- [ ] **Step 3: Commit**

```bash
git add reactflow/src/project-pipeline/ProjectPipelineViewer.jsx
git commit -m "refactor: update ProjectPipelineViewer to import from src/common/"
```

---

### Task 5: Update `ProjectRunPipelineViewer.jsx` imports

**Files:**
- Modify: `reactflow/src/project-run-pipeline/ProjectRunPipelineViewer.jsx`

**Interfaces:**
- Consumes: `applyElkLayout`, `EDGE_DEFAULTS` from `../common/layout`; `ModelNode` from `../common/nodes/ModelNode`; `AttributePanel` from `../common/AttributePanel`

- [ ] **Step 1: Replace the entire file with updated imports and remove duplicated code**

Replace `reactflow/src/project-run-pipeline/ProjectRunPipelineViewer.jsx` with:

```jsx
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  useNodesState,
  useEdgesState,
  useReactFlow,
  ReactFlowProvider,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';

import { EDGE_DEFAULTS, applyElkLayout } from '../common/layout';
import ModelNode from '../common/nodes/ModelNode';
import AttributePanel from '../common/AttributePanel';

const nodeTypes = { model: ModelNode };

function ProjectRunPipelineViewerInner({ loadUrl, saveUrl, csrfToken, attrPanelEl, runMeta }) {
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [selectedNode, setSelectedNode] = useState(null);
  const [selectedEdge, setSelectedEdge] = useState(null);
  const [isDirty, setIsDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const attrRootRef = useRef(null);
  const { toObject, setViewport } = useReactFlow();

  useEffect(() => {
    fetch(loadUrl, { credentials: 'same-origin' })
      .then(r => r.json())
      .then(async data => {
        const decorateEdges = edges => edges.map(e => ({ ...EDGE_DEFAULTS, ...e }));
        if (data.has_data) {
          setNodes(data.nodes || []);
          setEdges(decorateEdges(data.edges || []));
          if (data.viewport) setViewport(data.viewport);
        } else {
          const laid = await applyElkLayout(data.nodes || [], data.edges || []);
          setNodes(laid);
          setEdges(decorateEdges(data.edges || []));
        }
      });
  }, [loadUrl]);

  const onNodeClick = useCallback((_, node) => {
    setSelectedNode(node);
    setSelectedEdge(null);
  }, []);

  const onEdgeClick = useCallback((_, edge) => {
    setSelectedEdge(edge);
    setSelectedNode(null);
  }, []);

  const onPaneClick = useCallback(() => {
    setSelectedNode(null);
    setSelectedEdge(null);
  }, []);

  const handleNodesChange = useCallback((changes) => {
    onNodesChange(changes);
    const hasDrag = changes.some(c => c.type === 'position' && c.dragging === false);
    if (hasDrag) setIsDirty(true);
  }, [onNodesChange]);

  const handleSave = async () => {
    setSaving(true);
    await fetch(saveUrl, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
      body: JSON.stringify(toObject()),
    });
    setSaving(false);
    setIsDirty(false);
  };

  const metadataSaveUrl = '/api/pipeline/metadata/__entity_pk__/';

  const defaultNode = runMeta ? { id: '__run__', type: 'project_run', data: { _kind_label: 'Project Run', ...runMeta } } : null;

  const panel = (
    <AttributePanel
      selectedNode={selectedNode || defaultNode}
      selectedEdge={selectedEdge}
      saveUrl={metadataSaveUrl}
      csrfToken={csrfToken}
    />
  );

  useEffect(() => {
    if (!attrPanelEl) return;
    if (!attrRootRef.current) {
      attrRootRef.current = createRoot(attrPanelEl);
    }
    attrRootRef.current.render(panel);
  }, [selectedNode, selectedEdge, attrPanelEl]);

  return (
    <div style={{ width: '100%', height: '100%', position: 'relative' }}>
      <div style={{
        position: 'absolute', top: 10, left: 10, zIndex: 10,
        display: 'flex', gap: '8px', alignItems: 'center',
      }}>
        <button
          className="btn btn-sm"
          style={{ background: '#0079C2', color: '#fff', minWidth: '80px' }}
          onClick={handleSave}
          disabled={!isDirty || saving}
        >
          {saving ? 'Saving…' : isDirty ? '● Save' : 'Save'}
        </button>
      </div>

      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodesChange={handleNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeClick={onNodeClick}
        onEdgeClick={onEdgeClick}
        onPaneClick={onPaneClick}
        fitView
      >
        <Controls />
        <MiniMap />
        <Background variant="dots" gap={12} size={1} />
      </ReactFlow>
    </div>
  );
}

export default function ProjectRunPipelineViewer({ canvasEl, attrPanelEl, runMeta }) {
  const loadUrl = canvasEl.dataset.loadUrl;
  const saveUrl = canvasEl.dataset.saveUrl;
  const csrfToken = canvasEl.dataset.csrfToken;

  return (
    <ReactFlowProvider>
      <ProjectRunPipelineViewerInner
        loadUrl={loadUrl}
        saveUrl={saveUrl}
        csrfToken={csrfToken}
        attrPanelEl={attrPanelEl}
        runMeta={runMeta}
      />
    </ReactFlowProvider>
  );
}
```

- [ ] **Step 2: Verify no references to old paths remain**

```bash
grep -n 'project-pipeline/\|ELK_OPTIONS\|ARROW_MARKER\|applyElkLayout\|new ELK' reactflow/src/project-run-pipeline/ProjectRunPipelineViewer.jsx
```
Expected: no output (no matches).

- [ ] **Step 3: Commit**

```bash
git add reactflow/src/project-run-pipeline/ProjectRunPipelineViewer.jsx
git commit -m "refactor: update ProjectRunPipelineViewer to import from src/common/"
```

---

### Task 6: Verify final structure and build

**Files:** no changes

- [ ] **Step 1: Verify final directory structure**

```bash
find reactflow/src -type f | sort
```
Expected output (exactly these files, nothing else under `project-pipeline/nodes/`):
```
reactflow/src/common/AttributePanel.jsx
reactflow/src/common/layout.js
reactflow/src/common/nodes/BaseNode.jsx
reactflow/src/common/nodes/DatasetNode.jsx
reactflow/src/common/nodes/ModelNode.jsx
reactflow/src/common/nodes/ModelRunNode.jsx
reactflow/src/common/nodes/ProjectNode.jsx
reactflow/src/common/nodes/ProjectRunNode.jsx
reactflow/src/common/nodes/TaskNode.jsx
reactflow/src/common/nodes/TeamNode.jsx
reactflow/src/editor.jsx
reactflow/src/index.jsx
reactflow/src/project-pipeline/ProjectPipelineViewer.jsx
reactflow/src/project-pipeline/index.jsx
reactflow/src/project-run-pipeline/ProjectRunPipelineViewer.jsx
reactflow/src/project-run-pipeline/index.jsx
```

- [ ] **Step 2: Verify no cross-directory imports remain**

```bash
grep -rn 'project-pipeline/' reactflow/src/project-run-pipeline/
grep -rn 'project-run-pipeline/' reactflow/src/project-pipeline/
```
Expected: no output from either command.

- [ ] **Step 3: Run webpack build to confirm no import errors**

```bash
cd reactflow && npx webpack --mode development 2>&1 | tail -20
```
Expected: build completes with no errors (warnings about bundle size are OK).

- [ ] **Step 4: Final commit**

```bash
git add docs/superpowers/specs/2026-06-17-reactflow-shared-components-design.md
git add docs/superpowers/plans/2026-06-17-reactflow-shared-components.md
git commit -m "docs: add spec and plan for reactflow shared components refactor"
```
