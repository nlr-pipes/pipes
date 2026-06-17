import React from 'react';
import BaseNode from './BaseNode';

export default function ProjectRunNode({ data, selected }) {
  return <BaseNode data={data} selected={selected} color="#7DA544" icon="fa-solid fa-bars-progress" label="Project Run" />;
}
