import React from 'react';
import BaseNode from './BaseNode';

export default function ModelRunNode({ data, selected }) {
  return <BaseNode data={data} selected={selected} color="#D1D5D8" icon="fa-solid fa-rotate" label="Model Run" />;
}
