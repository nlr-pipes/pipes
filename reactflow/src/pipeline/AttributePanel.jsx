import React, { useState, useEffect } from 'react';

function toLabel(key) {
  return key.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

function renderValue(value) {
  if (typeof value === 'boolean') {
    return (
      <span className="badge" style={{ background: value ? '#7DA544' : '#626D72', color: '#fff' }}>
        {value ? 'Yes' : 'No'}
      </span>
    );
  }
  if (Array.isArray(value)) return value.join(', ');
  if (value === null || value === undefined) return <span className="text-muted">—</span>;
  if (typeof value === 'object') return JSON.stringify(value);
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
        <table className="table table-sm table-borderless">
          <tbody>
            {Object.entries(displayFields).map(([key, value]) => (
              <tr key={key}>
                <td className="text-muted small pe-3" style={{ whiteSpace: 'nowrap', width: '40%' }}>
                  {toLabel(key)}
                </td>
                <td className="small">
                  {typeof value === 'string' || typeof value === 'number' ? (
                    <input
                      type="text"
                      className="form-control form-control-sm"
                      value={editedMetadata[key] ?? ''}
                      onChange={e => handleChange(key, e.target.value)}
                    />
                  ) : (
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
