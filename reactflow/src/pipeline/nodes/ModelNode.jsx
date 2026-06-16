import React from 'react';
import BaseNode from './BaseNode';

export default function ModelNode({ data, selected }) {
  return <BaseNode data={data} selected={selected} color="#00A3E4" icon="fa-solid fa-cube" label="Model" />;
}
