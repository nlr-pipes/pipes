import React from 'react';
import BaseNode from './BaseNode';

export default function TeamNode({ data, selected }) {
  return <BaseNode data={data} selected={selected} color="#626D72" icon="fa-solid fa-users" label="Team" />;
}
