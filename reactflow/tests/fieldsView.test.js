import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

import { transformSync } from '@babel/core';

// No JSX test runner in this repo: compile the component with Babel (CommonJS) and render it on the server.
const SRC = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'src', 'common');
const nodeRequire = createRequire(import.meta.url);
const cache = new Map();

function load(file) {
  if (cache.has(file)) return cache.get(file).exports;
  const { code } = transformSync(fs.readFileSync(file, 'utf8'), {
    filename: file,
    configFile: false,
    babelrc: false,
    presets: [
      ['@babel/preset-env', { targets: { node: 'current' }, modules: 'commonjs' }],
      ['@babel/preset-react', { runtime: 'classic' }],
    ],
  });
  const mod = { exports: {} };
  cache.set(file, mod);
  const localRequire = (id) => (id.startsWith('.') ? load(path.resolve(path.dirname(file), id)) : nodeRequire(id));
  new Function('require', 'module', 'exports', code)(localRequire, mod, mod.exports);
  return mod.exports;
}

const React = nodeRequire('react');
const { renderToString } = nodeRequire('react-dom/server');
const FieldsView = load(path.join(SRC, 'FieldsView.jsx')).default;

const f = (name, label, widget, value, extra = {}) => ({
  name, label, widget, value,
  display: extra.display ?? (value === null || value === undefined ? '' : String(value)),
  children: extra.children ?? [],
  rows: extra.rows ?? [],
});
const text = (name, label, value) => f(name, label, 'text', value);

const fields = [
  text('name', 'Name', 'Grid Study'),
  f('owner', 'Owner', 'group', null, {
    children: [text('email', 'Email', 'jane.doe@example.gov'), text('first_name', 'First name', 'Jane')],
  }),
  f('scenarios', 'Scenarios', 'rows', null, {
    children: [text('name', 'Name', null), f('description', 'Description', 'textarea', null)],
    rows: [[text('name', 'Name', 'Baseline'), f('description', 'Description', 'textarea', 'Moderate load growth, in full.')]],
  }),
  f('milestones', 'Milestones', 'rows', null, {
    children: [text('name', 'Name', null), f('due', 'Due', 'date', null)],
    rows: [[text('name', 'Name', 'Kickoff'), f('due', 'Due', 'date', '2025-01-15T00:00:00Z')]],
  }),
  f('requirements', 'Requirements', 'dict', { load_growth: 0.02, years: [2025, 2030], note: '<script>alert(1)</script>' }),
];

const html = renderToString(React.createElement(FieldsView, { fields }));

test('overview and owner fields render', () => {
  assert.match(html, /Overview/);
  assert.match(html, /Grid Study/);
  assert.match(html, /jane\.doe@example\.gov/);
  assert.match(html, /First name/);
});

test('scenario name and description render in full', () => {
  assert.match(html, /Baseline/);
  assert.match(html, /Moderate load growth, in full\./);
});

test('milestone table has header and cells, with a scroll container', () => {
  assert.match(html, /<th[^>]*>Due<\/th>/);
  assert.match(html, />Kickoff</);
  assert.match(html, />2025-01-15</);
  assert.match(html, /overflow-x:auto/);
});

test('requirements pairs include the list value', () => {
  assert.match(html, /load_growth/);
  assert.match(html, /2025, 2030/);
});

test('values are escaped, never markup', () => {
  assert.ok(html.includes('&lt;script&gt;alert(1)&lt;/script&gt;'));
  assert.ok(!html.includes('<script>'));
});

test('sections are collapsible details with counts', () => {
  assert.match(html, /<details[^>]* open=""/);
  assert.match(html, /Scenarios<span[^>]*>1<\/span>/);
});

test('a single nested object (Owner) shows no count badge while collections do', () => {
  assert.match(html, /Owner<\/summary>/);
  assert.doesNotMatch(html, /Owner<span/);
  assert.match(html, /Milestones<span[^>]*>1<\/span>/);
});
