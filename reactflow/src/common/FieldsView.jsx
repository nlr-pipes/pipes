// reactflow/src/common/FieldsView.jsx
// Structured, read-only rendering of an entity's field descriptors.
// Every value is rendered as React text (never as markup).
import React from 'react';
import { buildViewModel, linkTarget } from './panelLogic.js';

const CAPTION_STYLE = { fontSize: '0.65rem', letterSpacing: '0.05em' };
const LABEL_CELL = { width: '30%', verticalAlign: 'top', overflowWrap: 'anywhere' };
const VALUE_CELL = { verticalAlign: 'top', whiteSpace: 'pre-line', overflowWrap: 'anywhere', fontSize: '0.78rem' };

// A single http(s) URL is a link that opens in a new tab; anything else is plain text (React escapes it).
function ValueText({ text }) {
  const href = linkTarget(text);
  return href ? <a href={href} target="_blank" rel="noopener noreferrer">{href}</a> : text;
}

function PairsTable({ rows }) {
  return (
    <table className="table table-sm table-striped mb-0">
      <tbody>
        {rows.map((row, i) => (
          <tr key={i}>
            <td className="text-muted small" style={LABEL_CELL}>{row.label}</td>
            <td style={VALUE_CELL}><ValueText text={row.text} /></td>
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
                <td key={c} style={{ ...VALUE_CELL, minWidth: 80 }}><ValueText text={cell} /></td>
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
        <table className="table table-sm table-striped mb-0">
          <tbody>
            {section.items.map((item, i) => (
              <tr key={i}><td style={VALUE_CELL}><ValueText text={item} /></td></tr>
            ))}
          </tbody>
        </table>
      );
    default:
      return <p className="mb-0" style={{ ...VALUE_CELL, width: 'auto' }}><ValueText text={section.text} /></p>;
  }
}

export default function FieldsView({ fields }) {
  const { overview, sections } = buildViewModel(fields);
  return (
    <div>
      {overview.length > 0 && (
        <div>
          <div className="small text-muted text-uppercase fw-semibold mb-2" style={CAPTION_STYLE}>Overview</div>
          <PairsTable rows={overview} />
        </div>
      )}
      {sections.map((section) => (
        <details key={section.key} open={!section.collapsed} className="mt-4">
          <summary
            className="small text-muted text-uppercase fw-semibold"
            style={{ ...CAPTION_STYLE, cursor: 'pointer', userSelect: 'none' }}
          >
            {section.label}
            {section.showCount !== false && (
              <span className="badge ms-2" style={{ background: '#626D72', color: '#fff' }}>{section.count}</span>
            )}
          </summary>
          <div className="mt-2">
            <SectionBody section={section} />
          </div>
        </details>
      ))}
    </div>
  );
}
