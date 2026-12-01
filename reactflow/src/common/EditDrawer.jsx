// reactflow/src/common/EditDrawer.jsx
// Right-hand drawer that hosts the Django update page (`?embed=1`) in an iframe.
import React, { useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { embedUrl, updateMessageAction } from './panelLogic.js';

// Above the site's assistant button/panel (1040/1050) and Bootstrap modals (1055), and far above the
// React Flow canvas (its controls and minimap stay under 10).
export const DRAWER_Z_INDEX = 1060;

const BACKDROP_STYLE = {
  position: 'fixed',
  top: 0,
  left: 0,
  width: '100vw',
  height: '100vh',
  background: 'rgba(0, 0, 0, 0.4)',
  zIndex: DRAWER_Z_INDEX,
};

const DRAWER_STYLE = {
  position: 'fixed',
  top: 0,
  right: 0,
  height: '100vh',
  width: 'min(1100px, 94vw)',
  display: 'flex',
  flexDirection: 'column',
  background: '#fff',
  borderRadius: 0,
  borderLeft: '1px solid #dee2e6',
  boxShadow: '-4px 0 16px rgba(0, 0, 0, 0.18)',
  zIndex: DRAWER_Z_INDEX + 1,
};

// The drawer markup without the portal, so it can be rendered on its own (server-side tests).
export function DrawerShell({ title, url, iframeRef, onClose }) {
  return (
    <>
      <div style={BACKDROP_STYLE} onClick={onClose} data-testid="edit-drawer-backdrop" />
      <div style={DRAWER_STYLE} role="dialog" aria-modal="true" aria-label={title}>
        <div
          className="d-flex align-items-center justify-content-between px-3 py-2 border-bottom"
          style={{ background: '#f8f9fa', flexShrink: 0 }}
        >
          <div className="fw-semibold" style={{ fontSize: '0.9rem' }}>{title}</div>
          <button type="button" className="btn-close" aria-label="Close" onClick={onClose} />
        </div>
        <iframe
          ref={iframeRef}
          title={title}
          src={embedUrl(url)}
          style={{ flex: '1 1 auto', width: '100%', border: 0, minHeight: 0 }}
        />
      </div>
    </>
  );
}

export default function EditDrawer({ url, title, onApplied, onClose }) {
  const iframeRef = useRef(null);
  const callbacks = useRef({ onApplied, onClose });
  callbacks.current = { onApplied, onClose };

  // Listeners exist only while the drawer is mounted (open).
  useEffect(() => {
    function onMessage(event) {
      const action = updateMessageAction(event, {
        origin: window.location.origin,
        source: iframeRef.current?.contentWindow,
      });
      if (!action) return;
      if (action.type === 'applied') callbacks.current.onApplied(action.entityPk, action.metadata);
      callbacks.current.onClose();
    }
    function onKeyDown(event) {
      if (event.key === 'Escape') callbacks.current.onClose();
    }
    window.addEventListener('message', onMessage);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('message', onMessage);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, []);

  return createPortal(
    <DrawerShell title={title} url={url} iframeRef={iframeRef} onClose={() => callbacks.current.onClose()} />,
    document.body,
  );
}
