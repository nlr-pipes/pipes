import React from 'react';
import { createRoot } from 'react-dom/client';
import ProjectRunPipelineViewer from './ProjectRunPipelineViewer';

window.initProjectRunPipelineViewer = function(canvasEl, attrPanelEl, runMeta) {
  if (!canvasEl) return;
  const root = createRoot(canvasEl);
  root.render(<ProjectRunPipelineViewer canvasEl={canvasEl} attrPanelEl={attrPanelEl} runMeta={runMeta} />);
};
