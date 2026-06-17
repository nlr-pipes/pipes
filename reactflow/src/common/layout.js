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
