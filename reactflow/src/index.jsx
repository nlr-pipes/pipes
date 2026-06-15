import React from 'react';
import { createRoot } from 'react-dom/client';
import DiagramEditor from './editor';

window.initDiagramEditor = function(elementId) {
  const container = document.getElementById(elementId);
  if (container) {
    const root = createRoot(container);
    root.render(<DiagramEditor />);
  }
};
