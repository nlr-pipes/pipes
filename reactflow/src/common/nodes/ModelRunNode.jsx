import React from 'react';
import BaseNode from './BaseNode';

export default function ModelRunNode({ data, selected }) {
  return <BaseNode data={data} selected={selected} color="#EE9521" icon="fa-solid fa-rotate" label="Model Run" />;
}
