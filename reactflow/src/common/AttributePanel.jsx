// reactflow/src/common/AttributePanel.jsx
import React, { useState, useEffect } from 'react';
import FieldsView from './FieldsView';
import EditDrawer from './EditDrawer';
import StageBadge from './StageBadge';
import { entityPkForNode, stripUiKeys, updateUrlForNode } from './panelLogic.js';

const FIELDS_KINDS = ['project', 'project_run', 'team', 'model', 'model_run', 'dataset', 'task'];

// ─── Helpers ────────────────────────────────────────────────────────────────

function toLabel(key) {
  return key.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

function isIsoDate(val) {
  return typeof val === 'string' && /^\d{4}-\d{2}-\d{2}/.test(val);
}

// ─── ReadOnlyFields (fallback while descriptors load or fail) ───────────────────────────────────────────────

const TEXT_STYLE = { whiteSpace: 'pre-line', overflowWrap: 'anywhere' };

function renderScalar(value) {
  if (value === null || value === undefined || value === '') return <span className="text-muted">—</span>;
  if (typeof value === 'boolean') {
    return <span className="badge" style={{ background: value ? '#7DA544' : '#626D72', color: '#fff' }}>{value ? 'Yes' : 'No'}</span>;
  }
  if (isIsoDate(String(value))) return String(value).slice(0, 10);
  return <span style={TEXT_STYLE}>{String(value)}</span>;
}

// One compact block per array item: `label: value` lines for objects, plain text otherwise.
function renderItemBlock(item, i) {
  const isObj = item !== null && typeof item === 'object' && !Array.isArray(item);
  return (
    <div key={i} className="mb-1 ps-2" style={{ borderLeft: '2px solid #e9ecef' }}>
      {isObj ? (
        Object.entries(item).map(([k, v]) => (
          <div key={k}>
            <span className="text-muted">{toLabel(k)}: </span>
            {renderValue(v)}
          </div>
        ))
      ) : renderValue(item)}
    </div>
  );
}

function renderValue(value) {
  if (value === null || value === undefined) return <span className="text-muted">—</span>;
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-muted">—</span>;
    if (value.every(v => v === null || typeof v !== 'object')) {
      return <span style={TEXT_STYLE}>{value.map(v => (typeof v === 'boolean' ? (v ? 'Yes' : 'No') : String(v))).join(', ')}</span>;
    }
    return <div>{value.map(renderItemBlock)}</div>;
  }
  if (typeof value === 'object') {
    const entries = Object.entries(value);
    if (entries.length === 0) return <span className="text-muted">—</span>;
    return (
      <table className="table table-sm mb-0" style={{ marginLeft: 8 }}>
        <tbody>
          {entries.map(([k, v]) => (
            <tr key={k}>
              <td className="text-muted small" style={{ whiteSpace: 'nowrap', width: '35%', verticalAlign: 'top' }}>{toLabel(k)}</td>
              <td className="small" style={{ verticalAlign: 'top' }}>{renderValue(v)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  }
  return renderScalar(value);
}

function ReadOnlyFields({ nodeData }) {
  const { name, ...rest } = nodeData;
  const fields = stripUiKeys(rest);
  return (
    <table className="table table-sm table-striped mb-0">
      <tbody>
        {Object.entries(fields).map(([key, value]) => (
          <tr key={key}>
            <td className="text-muted small" style={{ whiteSpace: 'nowrap', width: '30%', verticalAlign: 'top' }}>{toLabel(key)}</td>
            <td className="small" style={{ verticalAlign: 'top' }}>{renderValue(value)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

// ─── HandoffPanel (edge selected) ────────────────────────────────────────────

function HandoffPanel({ edge }) {
  const handoffs = edge.data?.handoffs || [];
  return (
    <div className="d-flex flex-column h-100">
      <div className="p-3 border-bottom" style={{ background: '#f8f9fa' }}>
        <div className="small text-muted text-uppercase fw-semibold" style={{ fontSize: '0.65rem', letterSpacing: '0.05em' }}>Handoff</div>
        <div className="fw-semibold" style={{ fontSize: '0.85rem' }}>{handoffs.length} handoff{handoffs.length !== 1 ? 's' : ''}</div>
      </div>
      <div className="flex-grow-1 overflow-auto p-3">
        {handoffs.length === 0 ? (
          <p className="text-muted small">No handoffs defined for this edge.</p>
        ) : (
          <table className="table table-sm table-striped mb-0">
            <thead>
              <tr>
                <th className="small">Description</th>
                <th className="small" style={{ whiteSpace: 'nowrap' }}>Start</th>
                <th className="small" style={{ whiteSpace: 'nowrap' }}>End</th>
                <th className="small">Notes</th>
              </tr>
            </thead>
            <tbody>
              {handoffs.map((h, i) => (
                <tr key={i}>
                  <td className="small">{h.description || '—'}</td>
                  <td className="small text-muted" style={{ whiteSpace: 'nowrap' }}>{h.scheduled_start ? h.scheduled_start.slice(0, 10) : '—'}</td>
                  <td className="small text-muted" style={{ whiteSpace: 'nowrap' }}>{h.scheduled_end ? h.scheduled_end.slice(0, 10) : '—'}</td>
                  <td className="small text-muted">{h.notes || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

// ─── AttributePanel ──────────────────────────────────────────────────────────

export default function AttributePanel({
  selectedNode,
  selectedEdge,
  updateUrls,
  onEntityUpdated,
  refreshKey = 0,
}) {
  const [fieldsState, setFieldsState] = useState({ pk: null, status: 'idle', data: null });
  const [refreshTick, setRefreshTick] = useState(0);   // bumped after an applied update to refetch descriptors
  const [drawerUrl, setDrawerUrl] = useState(null);    // update-page URL while the edit drawer is open

  const fieldsPk = selectedNode && FIELDS_KINDS.includes(selectedNode.type) ? entityPkForNode(selectedNode) : null;

  // Load the schema-driven field descriptors for the structured read-only view.
  useEffect(() => {
    if (fieldsPk === null) {
      setFieldsState({ pk: null, status: 'idle', data: null });
      return undefined;
    }
    let cancelled = false;
    // A refetch for the same entity keeps the previous descriptors on screen (no flash of the fallback view).
    setFieldsState(prev => ({ pk: fieldsPk, status: 'loading', data: prev.pk === fieldsPk ? prev.data : null }));
    fetch(`/api/entity/${fieldsPk}/fields/`, { credentials: 'same-origin' })
      .then(resp => (resp.ok ? resp.json() : Promise.reject(new Error(`HTTP ${resp.status}`))))
      .then(data => {
        if (!cancelled) setFieldsState({ pk: fieldsPk, status: 'ready', data });
      })
      .catch(() => {
        if (!cancelled) setFieldsState({ pk: fieldsPk, status: 'error', data: null });
      });
    return () => { cancelled = true; };
  }, [fieldsPk, refreshKey + refreshTick]);

  // Close the edit drawer whenever the selected node changes
  useEffect(() => {
    setDrawerUrl(null);
  }, [selectedNode?.id]);

  // Edge selected
  if (selectedEdge) return <HandoffPanel edge={selectedEdge} />;

  // Nothing selected
  if (!selectedNode) {
    return (
      <div className="p-4 text-muted small d-flex align-items-center justify-content-center h-100">
        <div className="text-center">
          <i className="fa-solid fa-arrow-pointer fa-2x mb-2 d-block" style={{ color: '#D1D5D8' }} />
          Select a node or edge to view its details.
        </div>
      </div>
    );
  }

  const { _kind_label, name } = selectedNode.data;
  // Descriptors for the selected entity (kept while a refetch for the same entity is in flight).
  const fieldsData = fieldsPk !== null && fieldsState.pk === fieldsPk && fieldsState.data ? fieldsState.data : null;
  const headerLabel = (fieldsData && fieldsData.kind_label) || _kind_label || selectedNode.type;
  const headerName = (fieldsData && fieldsData.name) || name;

  // Every kind a pipeline draws is edited only in the update-page drawer, and only when the server says
  // the user may edit. A node of any other kind shows no Edit button.
  const updateUrl = FIELDS_KINDS.includes(selectedNode.type) ? updateUrlForNode(selectedNode, updateUrls) : null;
  const canOpenDrawer = Boolean(updateUrl && fieldsData && fieldsData.can_edit);

  const handleApplied = (entityPk, metadata) => {
    setRefreshTick(t => t + 1);
    if (onEntityUpdated) onEntityUpdated(entityPk, metadata);
  };

  // Any close that is not an applied message may still follow an in-flight Apply (e.g. the user
  // dismissed the drawer while the request ran), so refetch the descriptors; old data stays visible.
  const handleDrawerClosed = () => {
    setDrawerUrl(null);
    setRefreshTick(t => t + 1);
  };

  return (
    <div className="d-flex flex-column h-100">
      <div className="p-3 border-bottom" style={{ background: '#f8f9fa' }}>
        <div className="small text-muted text-uppercase fw-semibold" style={{ fontSize: '0.65rem', letterSpacing: '0.05em' }}>
          {headerLabel}
        </div>
        <div className="fw-semibold">
          {headerName}
          {fieldsData && <StageBadge stage={fieldsData.stage} label={fieldsData.stage_label} />}
        </div>
      </div>

      <div className="flex-grow-1 overflow-auto p-3">
        {fieldsData ? (
          <FieldsView fields={fieldsData.fields} />
        ) : (
          <ReadOnlyFields nodeData={selectedNode.data} />
        )}
      </div>

      {canOpenDrawer && (
        <div className="p-3 border-top">
          <button
            className="btn btn-sm w-100"
            style={{ fontSize: '0.78rem', background: '#0079C2', color: '#fff' }}
            onClick={() => setDrawerUrl(updateUrl)}
          >
            Edit
          </button>
        </div>
      )}

      {drawerUrl && (
        <EditDrawer
          url={drawerUrl}
          title={`Edit ${headerLabel}: ${headerName}`}
          onApplied={handleApplied}
          onClose={handleDrawerClosed}
        />
      )}
    </div>
  );
}
