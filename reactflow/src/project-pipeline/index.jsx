import React from 'react';
import { createRoot } from 'react-dom/client';
import ProjectPipelineViewer from './ProjectPipelineViewer';

window.initProjectPipelineViewer = function(canvasEl, attrPanelEl, toolbarEl, projectMeta) {
  if (!canvasEl) return;
  const root = createRoot(canvasEl);
  root.render(<ProjectPipelineViewer canvasEl={canvasEl} attrPanelEl={attrPanelEl} toolbarEl={toolbarEl} projectMeta={projectMeta} />);
};
