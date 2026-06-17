import React from 'react';
import BaseNode from './BaseNode';

export default function ProjectNode({ data, selected }) {
  return <BaseNode data={data} selected={selected} color="#0079C2" icon="fa-solid fa-diagram-project" label="Project" />;
}
