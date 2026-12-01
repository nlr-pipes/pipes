// reactflow/src/common/AttributePanel.jsx
import React, { useState, useEffect, useCallback } from 'react';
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

function deepClone(obj) {
  return JSON.parse(JSON.stringify(obj));
}

// ─── RecursiveFieldEditor ────────────────────────────────────────────────────

function PrimitiveFieldInput({ fieldKey, value, onChange }) {
  if (isIsoDate(value)) {
    return (
      <input
        type="date"
        className="form-control form-control-sm"
        value={String(value).slice(0, 10)}
        onChange={e => onChange(fieldKey, e.target.value)}
      />
    );
  }
  if (typeof value === 'boolean') {
    return (
      <select
        className="form-select form-select-sm"
        value={value ? 'true' : 'false'}
        onChange={e => onChange(fieldKey, e.target.value === 'true')}
      >
        <option value="true">Yes</option>
        <option value="false">No</option>
      </select>
    );
  }
  if (typeof value === 'number') {
    return (
      <input
        type="number"
        className="form-control form-control-sm"
        value={value}
        onChange={e => onChange(fieldKey, Number(e.target.value))}
      />
    );
  }
  // string
  const str = value == null ? '' : String(value);
  if (str.length > 60) {
    return (
      <textarea
        className="form-control form-control-sm"
        rows={Math.min(6, Math.ceil(str.length / 60))}
        value={str}
        onChange={e => onChange(fieldKey, e.target.value)}
        style={{ resize: 'vertical' }}
      />
    );
  }
  return (
    <input
      type="text"
      className="form-control form-control-sm"
      value={str}
      onChange={e => onChange(fieldKey, e.target.value)}
    />
  );
}

function ArrayPrimitiveInput({ fieldKey, value, onChange }) {
  const text = Array.isArray(value) ? value.join('\n') : '';
  return (
    <textarea
      className="form-control form-control-sm"
      rows={Math.max(2, value.length + 1)}
      value={text}
      onChange={e => {
        const lines = e.target.value.split('\n').filter(l => l.trim() !== '');
        onChange(fieldKey, lines);
      }}
      placeholder="One item per line"
      style={{ resize: 'vertical' }}
    />
  );
}

function NestedObjectSection({ fieldKey, value, onChange }) {
  const entries = Object.entries(value);
  return (
    <details style={{ marginBottom: 4 }}>
      <summary className="small text-muted" style={{ cursor: 'pointer', userSelect: 'none' }}>
        {toLabel(fieldKey)}
      </summary>
      <div style={{ paddingLeft: 12, borderLeft: '2px solid #e9ecef', marginTop: 4 }}>
        <table className="table table-sm mb-0">
          <tbody>
            {entries.map(([k, v]) => (
              <tr key={k}>
                <td className="text-muted small" style={{ whiteSpace: 'nowrap', width: '35%', verticalAlign: 'top' }}>
                  {toLabel(k)}
                </td>
                <td className="small" style={{ verticalAlign: 'top' }}>
                  {typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean' || isIsoDate(v) ? (
                    <PrimitiveFieldInput
                      fieldKey={k}
                      value={v}
                      onChange={(subKey, newVal) => {
                        onChange(fieldKey, { ...value, [subKey]: newVal });
                      }}
                    />
                  ) : (
                    <span className="text-muted small">{JSON.stringify(v)}</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

function RecursiveFieldEditor({ draft, original, onChange }) {
  const { name, ...rest } = draft;
  const fields = stripUiKeys(rest);
  return (
    <table className="table table-sm table-striped mb-0">
      <tbody>
        {Object.entries(fields).map(([key, value]) => {
          if (Array.isArray(value)) {
            if (value.length === 0 || typeof value[0] !== 'object') {
              return (
                <tr key={key}>
                  <td className="text-muted small" style={{ whiteSpace: 'nowrap', width: '30%', verticalAlign: 'top' }}>{toLabel(key)}</td>
                  <td className="small" style={{ verticalAlign: 'top' }}>
                    <ArrayPrimitiveInput fieldKey={key} value={value} onChange={onChange} />
                  </td>
                </tr>
              );
            }
            // array of objects — read-only Phase 2
            return (
              <tr key={key}>
                <td className="text-muted small" style={{ whiteSpace: 'nowrap', width: '30%', verticalAlign: 'top' }}>{toLabel(key)}</td>
                <td className="small text-muted" style={{ verticalAlign: 'top' }}>{value.length} item{value.length !== 1 ? 's' : ''} (read-only)</td>
              </tr>
            );
          }
          if (value !== null && typeof value === 'object') {
            return (
              <tr key={key}>
                <td colSpan={2} style={{ padding: 0 }}>
                  <NestedObjectSection fieldKey={key} value={value} onChange={onChange} />
                </td>
              </tr>
            );
          }
          return (
            <tr key={key}>
              <td className="text-muted small" style={{ whiteSpace: 'nowrap', width: '30%', verticalAlign: 'top' }}>{toLabel(key)}</td>
              <td className="small" style={{ verticalAlign: 'top' }}>
                <PrimitiveFieldInput fieldKey={key} value={value} onChange={onChange} />
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

// ─── ReadOnlyPanel (view mode) ───────────────────────────────────────────────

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

// ─── ImpactPlanPanel ─────────────────────────────────────────────────────────

const IMPACT_ICON = { conflict: '●', warning: '▲' };
const IMPACT_COLOR = { conflict: '#dc3545', warning: '#ffc107' };

function ImpactPlanPanel({ plan, onBack, onApply, applying, applyError }) {
  const sorted = [...plan.impacts].sort((a, b) => {
    const order = { conflict: 0, warning: 1 };
    return (order[a.impact] ?? 2) - (order[b.impact] ?? 2);
  });

  return (
    <div className="d-flex flex-column h-100">
      <div className="p-3 border-bottom" style={{ background: '#f8f9fa' }}>
        <div className="small text-muted text-uppercase fw-semibold" style={{ fontSize: '0.65rem', letterSpacing: '0.05em' }}>
          Impact Plan
        </div>
        <div className="fw-semibold" style={{ fontSize: '0.85rem' }}>
          {plan.entity_kind ? toLabel(plan.entity_kind) : ''} · {plan.entity_name}
        </div>
      </div>

      <div className="flex-grow-1 overflow-auto p-3">
        {plan.change_summary && plan.change_summary.length > 0 && (
          <div className="mb-3">
            <div className="small text-muted text-uppercase fw-semibold mb-1" style={{ fontSize: '0.65rem' }}>Changes</div>
            {plan.change_summary.map((c, i) => (
              <div key={i} className="small d-flex gap-2" style={{ fontSize: '0.75rem' }}>
                <span className="text-muted" style={{ minWidth: 110 }}>{toLabel(c.field)}</span>
                <span>{String(c.from || '—').slice(0, 10)}</span>
                <span className="text-muted">→</span>
                <span className="fw-semibold">{String(c.to || '—').slice(0, 10)}</span>
              </div>
            ))}
          </div>
        )}

        {sorted.length === 0 ? (
          <p className="small text-muted">No conflicts or warnings detected.</p>
        ) : (
          <>
            <div className="small text-muted text-uppercase fw-semibold mb-2" style={{ fontSize: '0.65rem' }}>
              Affected Entities ({sorted.length})
            </div>
            {sorted.map((row, i) => (
              <div key={i} className="mb-2 p-2" style={{ borderLeft: `3px solid ${IMPACT_COLOR[row.impact]}`, background: '#fafafa', borderRadius: '0 4px 4px 0' }}>
                <div className="small fw-semibold" style={{ color: IMPACT_COLOR[row.impact], fontSize: '0.75rem' }}>
                  {IMPACT_ICON[row.impact]} {row.entity_name}
                </div>
                <div className="text-muted" style={{ fontSize: '0.68rem' }}>{toLabel(row.kind)} · {row.direction}</div>
                {row.message && <div className="small mt-1" style={{ fontSize: '0.70rem' }}>{row.message}</div>}
              </div>
            ))}
          </>
        )}
      </div>

      <div className="p-3 border-top">
        {applyError && (
          <div className="alert alert-danger py-1 px-2 mb-2" style={{ fontSize: '0.75rem' }}>
            {applyError}
          </div>
        )}
        <div className="d-flex gap-2">
          <button className="btn btn-sm btn-outline-secondary flex-shrink-0" onClick={onBack} disabled={applying}>
            Back
          </button>
          <button
            className="btn btn-sm flex-grow-1"
            style={{ background: plan.can_apply ? '#0079C2' : '#dee2e6', color: plan.can_apply ? '#fff' : '#6c757d' }}
            onClick={onApply}
            disabled={!plan.can_apply || applying}
          >
            {applying ? 'Applying…' : 'Apply'}
          </button>
        </div>
      </div>
    </div>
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
  csrfToken,
  impactUrl,
  applyUrl,
  onHighlightsChange,
  onNodeDataUpdated,
  updateUrls,
  onEntityUpdated,
  refreshKey = 0,
}) {
  const [mode, setMode] = useState('view');   // 'view' | 'edit' | 'impact'
  const [draft, setDraft] = useState(null);
  const [original, setOriginal] = useState(null);
  const [isDirty, setIsDirty] = useState(false);
  const [impactPlan, setImpactPlan] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState(null);
  const [applying, setApplying] = useState(false);
  const [applyError, setApplyError] = useState(null);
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
    // A refetch for the same entity keeps the previous descriptors on screen (no flash of the legacy view).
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

  // Reset to view mode whenever selected node changes
  useEffect(() => {
    if (selectedNode) {
      const clone = deepClone(selectedNode.data);
      setDraft(clone);
      setOriginal(deepClone(selectedNode.data));
      setIsDirty(false);
      setMode('view');
      setImpactPlan(null);
      setSubmitError(null);
      setDrawerUrl(null);
      if (onHighlightsChange) onHighlightsChange({});
    }
  }, [selectedNode?.id]);

  const handleFieldChange = useCallback((key, value) => {
    setDraft(prev => ({ ...prev, [key]: value }));
    setIsDirty(true);
    if (mode === 'view') setMode('edit');
  }, [mode]);

  const handleSubmit = async () => {
    if (!selectedNode || !impactUrl) return;
    setSubmitting(true);
    try {
      // Build proposed_changes: diff draft vs original
      const proposedChanges = {};
      for (const key of Object.keys(draft)) {
        if (key.startsWith('_')) continue;
        if (JSON.stringify(draft[key]) !== JSON.stringify(original[key])) {
          proposedChanges[key] = draft[key];
        }
      }
      const entityPk = selectedNode.data._entity_pk || selectedNode.id;
      const url = impactUrl.replace('__entity_pk__', entityPk);
      const resp = await fetch(url, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
        body: JSON.stringify({ proposed_changes: proposedChanges }),
      });
      const plan = await resp.json();
      if (!resp.ok) {
        setSubmitting(false);
        return;
      }
      setSubmitError(null);
      setImpactPlan(plan);
      setSubmitting(false);
      setMode('impact');
      if (onHighlightsChange) {
        const map = {};
        (plan.impacts || []).forEach(row => { map[String(row.entity_id)] = row.impact; });
        onHighlightsChange(map);
      }
    } catch (e) {
      setSubmitting(false);
      setSubmitError('Failed to analyze impact. Please try again.');
    }
  };

  const handleBack = () => {
    setMode('edit');
    setImpactPlan(null);
    setSubmitError(null);
    if (onHighlightsChange) onHighlightsChange({});
  };

  const handleApply = async () => {
    if (!selectedNode || !applyUrl) return;
    setApplying(true);
    setApplyError(null);
    try {
      const entityPk = selectedNode.data._entity_pk || selectedNode.id;
      const url = applyUrl.replace('__entity_pk__', entityPk);
      const resp = await fetch(url, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
        body: JSON.stringify({ metadata: stripUiKeys(draft) }),
      });
      const result = await resp.json();
      setApplying(false);
      if (resp.ok) {
        if (onNodeDataUpdated) onNodeDataUpdated(selectedNode.id, result.metadata);
        if (onHighlightsChange) onHighlightsChange({});
        setMode('view');
        setIsDirty(false);
        setImpactPlan(null);
        setApplyError(null);
        setDraft(deepClone(result.metadata));
        setOriginal(deepClone(result.metadata));
      } else {
        const msg = result.errors ? result.errors.join('; ') : result.error || 'Apply failed.';
        setApplyError(msg);
      }
    } catch (e) {
      setApplying(false);
      setApplyError('Network error. Please try again.');
    }
  };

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

  // project / project_run / team / model / model_run / dataset / task are edited only in the update-page drawer, and only when the server says
  // the user may edit; every other kind keeps the inline editor.
  const usesDrawer = FIELDS_KINDS.includes(selectedNode.type);
  const updateUrl = usesDrawer ? updateUrlForNode(selectedNode, updateUrls) : null;
  const canOpenDrawer = Boolean(updateUrl && fieldsData && fieldsData.can_edit);
  const showEditButton = usesDrawer ? canOpenDrawer : true;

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

  // Impact mode
  if (mode === 'impact' && impactPlan) {
    return <ImpactPlanPanel plan={impactPlan} onBack={handleBack} onApply={handleApply} applying={applying} applyError={applyError} />;
  }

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
        {mode === 'view' ? (
          fieldsData ? (
            <FieldsView fields={fieldsData.fields} />
          ) : (
            <ReadOnlyFields nodeData={draft || selectedNode.data} />
          )
        ) : (
          <RecursiveFieldEditor
            draft={draft}
            original={original}
            onChange={handleFieldChange}
          />
        )}
      </div>

      {(mode !== 'view' || showEditButton) && (
      <div className="p-3 border-top">
          {mode === 'view' ? (
            showEditButton && (
              <button
                className="btn btn-sm w-100"
                style={{ fontSize: '0.78rem', background: '#0079C2', color: '#fff' }}
                onClick={() => (usesDrawer ? setDrawerUrl(updateUrl) : setMode('edit'))}
              >
                Edit
              </button>
            )
          ) : (
            <>
              {submitError && (
                <div className="alert alert-danger py-1 px-2 mb-2" style={{ fontSize: '0.75rem' }}>
                  {submitError}
                </div>
              )}
              <div className="d-flex gap-2">
                <button
                  className="btn btn-sm btn-outline-secondary flex-shrink-0"
                  onClick={() => {
                    setDraft(deepClone(original));
                    setIsDirty(false);
                    setMode('view');
                    if (onHighlightsChange) onHighlightsChange({});
                  }}
                >
                  Cancel
                </button>
                <button
                  className="btn btn-sm flex-grow-1"
                  style={{ background: isDirty ? '#0079C2' : '#dee2e6', color: isDirty ? '#fff' : '#6c757d' }}
                  onClick={handleSubmit}
                  disabled={!isDirty || submitting}
                >
                  {submitting ? 'Checking…' : 'Submit'}
                </button>
              </div>
            </>
          )}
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
