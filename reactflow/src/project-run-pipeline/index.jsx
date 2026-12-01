import React from 'react';
import { createRoot } from 'react-dom/client';
import ProjectRunPipelineViewer from './ProjectRunPipelineViewer';

window.initProjectRunPipelineViewer = function(canvasEl, attrPanelEl, runMeta, toolbarEl, updateUrls) {
  if (!canvasEl) return;
  const root = createRoot(canvasEl);
  root.render(<ProjectRunPipelineViewer canvasEl={canvasEl} attrPanelEl={attrPanelEl} toolbarEl={toolbarEl} runMeta={runMeta} updateUrls={updateUrls} />);
};
