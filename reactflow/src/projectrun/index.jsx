import React from 'react';
import { createRoot } from 'react-dom/client';
import ProjectRunViewer from './ProjectRunViewer';

window.initProjectRunViewer = function(canvasEl, attrPanelEl, runMeta) {
  if (!canvasEl) return;
  const root = createRoot(canvasEl);
  root.render(<ProjectRunViewer canvasEl={canvasEl} attrPanelEl={attrPanelEl} runMeta={runMeta} />);
};
