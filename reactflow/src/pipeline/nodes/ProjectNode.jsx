import React from 'react';
import { Handle, Position } from '@xyflow/react';

const nodeStyle = {
  background: '#fff',
  border: '1px solid #dee2e6',
  borderRadius: '6px',
  minWidth: '180px',
  boxShadow: '0 1px 4px rgba(0,0,0,0.08)',
};

const headerStyle = {
  background: '#0079C2',
  color: '#fff',
  padding: '4px 10px',
  borderRadius: '5px 5px 0 0',
  fontSize: '0.7rem',
  fontWeight: 600,
  display: 'flex',
  alignItems: 'center',
  gap: '6px',
};

const bodyStyle = {
  padding: '6px 10px',
  fontSize: '0.8rem',
  color: '#212529',
};

export default function ProjectNode({ data, selected }) {
  return (
    <div style={{ ...nodeStyle, outline: selected ? '2px solid #0079C2' : 'none' }}>
      <Handle type="target" position={Position.Top} />
      <div style={headerStyle}>
        <i className="fa-solid fa-diagram-project" />
        Project
      </div>
      <div style={bodyStyle}>{data.name}</div>
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}
