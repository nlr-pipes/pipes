// reactflow/src/common/StageBadge.jsx
import React from 'react';
import { stageBadge } from './panelLogic.js';

// The entity's stage as a small rounded badge (badges keep rounded corners); nothing when it has none.
export default function StageBadge({ stage, label }) {
  const badge = stageBadge(stage, label);
  if (!badge) return null;
  return (
    <span
      className="badge ms-2"
      data-stage={stage}
      style={{ background: badge.background, color: badge.color, fontSize: '0.65rem', verticalAlign: 'middle' }}
    >
      {badge.text}
    </span>
  );
}
