import React from 'react';
import BaseNode from './BaseNode';

export default function TaskNode({ data, selected }) {
  return <BaseNode data={data} selected={selected} color="#FFC423" icon="fa-solid fa-list-check" label="Task" />;
}
