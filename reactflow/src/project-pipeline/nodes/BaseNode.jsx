import React from 'react';
import { Handle, Position } from '@xyflow/react';

const NODE_SIZE = 140;

const handleStyle = {
  width: 2,
  height: 2,
  minWidth: 2,
  minHeight: 2,
  background: '#adb5bd',
  border: 'none',
  borderRadius: '50%',
};

export default function BaseNode({ data, selected, color, icon, label }) {
  return (
    <div style={{
      width: NODE_SIZE,
      height: NODE_SIZE,
      background: '#fff',
      border: `1.5px solid ${selected ? '#0079C2' : '#dee2e6'}`,
      borderRadius: 6,
      boxShadow: selected ? '0 0 0 2px rgba(0,121,194,0.25)' : '0 1px 3px rgba(0,0,0,0.10)',
      display: 'flex',
      flexDirection: 'column',
      overflow: 'hidden',
    }}>
      {/* 1 handle per border, centered */}
      <Handle type="target" position={Position.Top}    style={handleStyle} />
      <Handle type="source" position={Position.Bottom} style={handleStyle} />
      <Handle type="target" position={Position.Left}   style={handleStyle} />
      <Handle type="source" position={Position.Right}  style={handleStyle} />

      {/* Header — centered label */}
      <div style={{
        background: color,
        color: '#fff',
        padding: '5px 8px',
        fontSize: '0.55rem',
        fontWeight: 600,
        letterSpacing: '0.03em',
        textTransform: 'uppercase',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        gap: 5,
        flexShrink: 0,
      }}>
        <i className={icon} style={{ fontSize: '0.6rem' }} />
        {label}
      </div>

      {/* Body — name centered */}
      <div style={{
        flex: 1,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '4px 8px',
        fontSize: '0.58rem',
        fontWeight: 400,
        color: '#343a40',
        textAlign: 'center',
        wordBreak: 'break-word',
        lineHeight: 1.35,
      }}>
        {data.name}
      </div>
    </div>
  );
}
