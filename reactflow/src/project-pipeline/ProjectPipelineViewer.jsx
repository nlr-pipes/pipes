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
import { applyRootUpdate } from '../common/panelLogic.js';

const nodeTypes = {
  project: ProjectNode,
  project_run: ProjectRunNode,
  model: ModelNode,
  model_run: ModelRunNode,
  dataset: DatasetNode,
  team: TeamNode,
  task: TaskNode,
};

function ProjectPipelineViewerInner({ loadUrl, saveUrl, csrfToken, attrPanelEl, toolbarEl, projectMeta, updateUrls }) {
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [selectedNode, setSelectedNode] = useState(null);
  const [selectedEdge, setSelectedEdge] = useState(null);
  const [isDirty, setIsDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [nodeHighlights, setNodeHighlights] = useState({});
  const [rootMeta, setRootMeta] = useState(projectMeta);   // default-node metadata; keeps _entity_pk
  const attrRootRef = useRef(null);
  const toolbarRootRef = useRef(null);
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

  const handleNodeDataUpdated = useCallback((entityId, newMetadata) => {
    setNodes(prev => prev.map(n =>
      n.id === String(entityId)
        ? { ...n, data: { ...n.data, ...newMetadata } }
        : n
    ));
    setSelectedNode(prev =>
      prev && prev.id === String(entityId)
        ? { ...prev, data: { ...prev.data, ...newMetadata } }
        : prev
    );
  }, []);

  // After an applied update from the edit drawer: refresh the default node and the canvas/selected node.
  const handleEntityUpdated = useCallback((entityPk, metadata) => {
    setRootMeta(prev => applyRootUpdate(prev, entityPk, metadata));
    handleNodeDataUpdated(entityPk, metadata);
    // Lets server-rendered page parts (e.g. the run page header) refresh themselves.
    window.dispatchEvent(new CustomEvent('pipes:entity-updated', { detail: { entityPk, metadata } }));
  }, [handleNodeDataUpdated]);

  const highlightedNodes = nodes.map(n => {
    const status = nodeHighlights[n.id];
    if (!status) return n;
    return { ...n, data: { ...n.data, _highlight: status } };
  });

  const defaultNode = rootMeta
    ? { id: '__project__', type: 'project', data: { _kind_label: 'Project', ...rootMeta } }
    : null;

  const impactUrl = '/api/pipeline/impact/__entity_pk__/';
  const applyUrl = '/api/pipeline/apply/__entity_pk__/';

  const panel = (
    <AttributePanel
      selectedNode={selectedNode || defaultNode}
      selectedEdge={selectedEdge}
      csrfToken={csrfToken}
      impactUrl={impactUrl}
      applyUrl={applyUrl}
      onHighlightsChange={setNodeHighlights}
      onNodeDataUpdated={handleNodeDataUpdated}
      updateUrls={updateUrls}
      onEntityUpdated={handleEntityUpdated}
    />
  );

  useEffect(() => {
    if (!attrPanelEl) return;
    if (!attrRootRef.current) attrRootRef.current = createRoot(attrPanelEl);
    attrRootRef.current.render(panel);
  }, [selectedNode, selectedEdge, nodeHighlights, attrPanelEl, rootMeta, updateUrls]);

  useEffect(() => {
    if (!toolbarEl) return;
    if (!toolbarRootRef.current) {
      toolbarRootRef.current = createRoot(toolbarEl);
    }
    toolbarRootRef.current.render(
      <button
        className={`btn btn-sm ${isDirty ? 'btn-warning' : 'btn-outline-secondary'}`}
        style={{ fontSize: '0.78rem', minWidth: '72px', marginLeft: 'auto', borderRadius: 0, border: 'none', borderLeft: '1px solid #dee2e6', alignSelf: 'stretch' }}
        onClick={handleSave}
        disabled={!isDirty || saving}
      >
        {saving ? 'Saving…' : isDirty ? '· Unsaved' : 'Saved'}
      </button>
    );
  }, [isDirty, saving, toolbarEl]);

  return (
    <div style={{ width: '100%', height: '100%', position: 'relative' }}>
      <ReactFlow
        nodes={highlightedNodes}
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

export default function ProjectPipelineViewer({ canvasEl, attrPanelEl, toolbarEl, projectMeta, updateUrls }) {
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
        toolbarEl={toolbarEl}
        projectMeta={projectMeta}
        updateUrls={updateUrls}
      />
    </ReactFlowProvider>
  );
}
