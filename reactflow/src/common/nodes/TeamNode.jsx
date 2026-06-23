import React from 'react';
import BaseNode from './BaseNode';

export default function TeamNode({ data, selected }) {
  return <BaseNode data={data} selected={selected} color="#8E44AD" icon="fa-solid fa-users" label="Team" />;
}
