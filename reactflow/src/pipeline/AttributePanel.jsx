import React, { useState, useEffect } from 'react';

function toLabel(key) {
  return key.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

function renderValue(value) {
  if (value === null || value === undefined) {
    return <span className="text-muted">—</span>;
  }
  if (typeof value === 'boolean') {
    return (
      <span className="badge" style={{ background: value ? '#7DA544' : '#626D72', color: '#fff' }}>
        {value ? 'Yes' : 'No'}
      </span>
    );
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-muted">—</span>;
    return (
      <ul className="mb-0" style={{ fontSize: '0.78rem', paddingLeft: '1rem', listStylePosition: 'inside' }}>
        {value.map((item, i) => (
          <li key={i} style={{ paddingTop: '1px', paddingBottom: '1px' }}>{renderValue(item)}</li>
        ))}
      </ul>
    );
  }
  if (typeof value === 'object') {
    const entries = Object.entries(value);
    if (entries.length === 0) return <span className="text-muted">—</span>;
    return (
      <div style={{
        background: '#fff',
        border: '1px solid #e9ecef',
        borderRadius: '4px',
        padding: '4px 6px',
        fontSize: '0.75rem',
      }}>
        {entries.map(([k, v]) => (
          <div key={k} style={{ display: 'flex', gap: '6px', padding: '1px 0' }}>
            <span className="text-muted" style={{ whiteSpace: 'nowrap', minWidth: '35%', flexShrink: 0 }}>
              {toLabel(k)}
            </span>
            <span style={{ wordBreak: 'break-word' }}>{renderValue(v)}</span>
          </div>
        ))}
      </div>
    );
  }
  if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}(T|$)/.test(value)) {
    return value.slice(0, 10);
  }
  return String(value);
}

export default function AttributePanel({ selectedNode, saveUrl, csrfToken }) {
  const [editedMetadata, setEditedMetadata] = useState({});
  const [isDirty, setIsDirty] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (selectedNode) {
      setEditedMetadata({ ...selectedNode.data });
      setIsDirty(false);
    }
  }, [selectedNode?.id]);

  const handleChange = (key, value) => {
    setEditedMetadata(prev => ({ ...prev, [key]: value }));
    setIsDirty(true);
  };

  const handleSave = async () => {
    setSaving(true);
    await fetch(saveUrl.replace('__entity_pk__', selectedNode.id), {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': csrfToken,
      },
      body: JSON.stringify({ metadata: editedMetadata }),
    });
    setSaving(false);
    setIsDirty(false);
  };

  if (!selectedNode) {
    return (
      <div className="p-4 text-muted small d-flex align-items-center justify-content-center h-100">
        <div className="text-center">
          <i className="fa-solid fa-arrow-pointer fa-2x mb-2 d-block" style={{ color: '#D1D5D8' }} />
          Select a node to view its details.
        </div>
      </div>
    );
  }

  const { _kind_label, _version, name, ...displayFields } = selectedNode.data;

  return (
    <div className="d-flex flex-column h-100">
      <div className="p-3 border-bottom" style={{ background: '#f8f9fa' }}>
        <div className="small text-muted text-uppercase fw-semibold" style={{ fontSize: '0.65rem', letterSpacing: '0.05em' }}>
          {_kind_label || selectedNode.type}
        </div>
        <div className="fw-semibold">{name}</div>
      </div>

      <div className="flex-grow-1 overflow-auto p-3">
        <table className="table table-sm table-striped mb-0">
          <tbody>
            {Object.entries(displayFields).map(([key, value]) => (
              <tr key={key}>
                <td className="text-muted small" style={{ whiteSpace: 'nowrap', width: '28%', verticalAlign: 'top' }}>
                  {toLabel(key)}
                </td>
                <td className="small" style={{ verticalAlign: 'top' }}>
                  {typeof value === 'string' || typeof value === 'number' ? (() => {
                    const displayVal = typeof editedMetadata[key] === 'string' && /^\d{4}-\d{2}-\d{2}T/.test(editedMetadata[key])
                      ? editedMetadata[key].slice(0, 10)
                      : (editedMetadata[key] ?? '');
                    const isLong = typeof displayVal === 'string' && displayVal.length > 60;
                    return isLong ? (
                      <textarea
                        className="form-control form-control-sm"
                        rows={Math.min(6, Math.ceil(displayVal.length / 60))}
                        value={displayVal}
                        onChange={e => handleChange(key, e.target.value)}
                        style={{ resize: 'vertical' }}
                      />
                    ) : (
                      <input
                        type="text"
                        className="form-control form-control-sm"
                        value={displayVal}
                        onChange={e => handleChange(key, e.target.value)}
                      />
                    );
                  })() : (
                    renderValue(value)
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="p-3 border-top">
        <button
          className="btn btn-sm w-100"
          style={{ background: '#0079C2', color: '#fff' }}
          onClick={handleSave}
          disabled={!isDirty || saving}
        >
          {saving ? 'Saving…' : isDirty ? '● Save' : 'Save'}
        </button>
      </div>
    </div>
  );
}
