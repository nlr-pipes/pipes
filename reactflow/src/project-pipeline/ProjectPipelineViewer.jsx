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
import ELK from 'elkjs/lib/elk.bundled.js';

import ProjectNode from './nodes/ProjectNode';
import ProjectRunNode from './nodes/ProjectRunNode';
import ModelNode from './nodes/ModelNode';
import ModelRunNode from './nodes/ModelRunNode';
import DatasetNode from './nodes/DatasetNode';
import TeamNode from './nodes/TeamNode';
import TaskNode from './nodes/TaskNode';
import AttributePanel from './AttributePanel';

const nodeTypes = {
  project: ProjectNode,
  project_run: ProjectRunNode,
  model: ModelNode,
  model_run: ModelRunNode,
  dataset: DatasetNode,
  team: TeamNode,
  task: TaskNode,
};

const ELK_OPTIONS = {
  'elk.algorithm': 'layered',
  'elk.direction': 'DOWN',
  'elk.layered.spacing.nodeNodeBetweenLayers': '80',
  'elk.spacing.nodeNode': '50',
};

const ARROW_MARKER = { type: 'arrowclosed', width: 8, height: 8, color: '#adb5bd' };

const EDGE_DEFAULTS = {
  type: 'default',
  markerEnd: ARROW_MARKER,
  style: { stroke: '#adb5bd', strokeWidth: 1 },
  label: '',
  labelStyle: { fontSize: '0.55rem', fill: '#6c757d' },
  labelBgStyle: { fill: '#fff', fillOpacity: 0.85 },
};

async function applyElkLayout(nodes, edges) {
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
