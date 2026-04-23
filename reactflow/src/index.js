import React from 'react';
import { createRoot } from 'react-dom/client';
import DiagramEditor from './editor';

// Mount React component when DOM element is present
window.initDiagramEditor = function(elementId) {
  const container = document.getElementById(elementId);
  if (container) {
    const root = createRoot(container);
    root.render(React.createElement(DiagramEditor));
  }
};
