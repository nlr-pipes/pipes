import React from 'react';
import { createRoot } from 'react-dom/client';
import PipelineViewer from './PipelineViewer';

window.initPipelineViewer = function(canvasEl, attrPanelEl) {
  if (!canvasEl) return;
  const root = createRoot(canvasEl);
  root.render(<PipelineViewer canvasEl={canvasEl} attrPanelEl={attrPanelEl} />);
};
