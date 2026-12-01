// reactflow/src/common/FieldsView.jsx
// Structured, read-only rendering of an entity's field descriptors.
// Every value is rendered as React text (never as markup).
import React from 'react';
import { buildViewModel } from './panelLogic.js';

const CAPTION_STYLE = { fontSize: '0.65rem', letterSpacing: '0.05em' };
const LABEL_CELL = { whiteSpace: 'nowrap', width: '30%', verticalAlign: 'top' };
const VALUE_CELL = { verticalAlign: 'top', whiteSpace: 'pre-line', overflowWrap: 'anywhere', fontSize: '0.78rem' };

function PairsTable({ rows }) {
  return (
    <table className="table table-sm table-striped mb-0">
      <tbody>
        {rows.map((row, i) => (
          <tr key={i}>
            <td className="text-muted small" style={LABEL_CELL}>{row.label}</td>
            <td style={VALUE_CELL}>{row.text}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function DataTable({ columns, rows }) {
  return (
    <div style={{ overflowX: 'auto' }}>
      <table className="table table-sm table-bordered mb-0">
        <thead>
          <tr>
            {columns.map((c, i) => (
              <th key={i} className="small text-muted" style={{ whiteSpace: 'nowrap', fontSize: '0.72rem' }}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, r) => (
            <tr key={r}>
              {row.map((cell, c) => (
                <td key={c} style={{ ...VALUE_CELL, minWidth: 80 }}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function SectionBody({ section }) {
  if (section.count === 0) return <div className="text-muted small">—</div>;
  switch (section.kind) {
    case 'pairs':
      return <PairsTable rows={section.pairs} />;
    case 'table':
      return <DataTable columns={section.columns} rows={section.rows} />;
    case 'list':
      return (
        <ul className="mb-0 ps-3" style={{ fontSize: '0.78rem', overflowWrap: 'anywhere', whiteSpace: 'pre-line' }}>
          {section.items.map((item, i) => <li key={i}>{item}</li>)}
        </ul>
      );
    default:
      return <p className="mb-0" style={{ ...VALUE_CELL, width: 'auto' }}>{section.text}</p>;
  }
}

export default function FieldsView({ fields }) {
  const { overview, sections } = buildViewModel(fields);
  return (
    <div>
      {overview.length > 0 && (
        <div className="mb-3">
          <div className="small text-muted text-uppercase fw-semibold mb-1" style={CAPTION_STYLE}>Overview</div>
          <PairsTable rows={overview} />
        </div>
      )}
      {sections.map((section) => (
        <details key={section.key} open={!section.collapsed} className="mb-2">
          <summary
            className="small text-muted text-uppercase fw-semibold"
            style={{ ...CAPTION_STYLE, cursor: 'pointer', userSelect: 'none' }}
          >
            {section.label}
            {section.showCount !== false && (
              <span className="badge ms-2" style={{ background: '#626D72', color: '#fff' }}>{section.count}</span>
            )}
          </summary>
          <div className="mt-1">
            <SectionBody section={section} />
          </div>
        </details>
      ))}
    </div>
  );
}
