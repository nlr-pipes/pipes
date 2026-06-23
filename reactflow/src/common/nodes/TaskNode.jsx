import React from 'react';
import BaseNode from './BaseNode';

export default function TaskNode({ data, selected }) {
  return <BaseNode data={data} selected={selected} color="#8B5E3C" icon="fa-solid fa-list-check" label="Task" />;
}
