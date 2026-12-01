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

test('labels are readable text from the field names', () => {
  const view = renderToString(React.createElement(FieldsView, {
    fields: [
      text('scheduled_start', 'scheduled_start', '2026-03-01'),
      f('scenario_mappings', 'scenario_mappings', 'rows', null, {
        children: [text('model_scenario', 'x', null)],
        rows: [[text('model_scenario', 'x', 'base')]],
      }),
    ],
  }));
  assert.match(view, />Scheduled start</);
  assert.match(view, /Scenario mappings/);
  assert.match(view, /<th[^>]*>Model scenario<\/th>/);
  assert.doesNotMatch(view, /scheduled_start/);
});

test('the overview label cell wraps long words', () => {
  assert.match(html, /<td class="text-muted small" style="[^"]*overflow-wrap:anywhere[^"]*">Name<\/td>/);
});

test('a single http(s) URL is a link in every kind of cell, and no other scheme is', () => {
  const url = 'https://github.com/nrel/pipes';
  const link = `<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`;
  const view = renderToString(React.createElement(FieldsView, {
    fields: [
      text('location', 'Location', `  ${url}  `),
      f('source_code', 'x', 'group', null, { children: [text('location', 'x', url)] }),
      f('relevant_links', 'x', 'list', [url]),
      f('links', 'x', 'rows', null, { children: [text('url', 'x', null)], rows: [[text('url', 'x', url)]] }),
      f('raw', 'x', 'readonly', url),
      text('script', 'Script', 'javascript:alert(1)'),
      text('mixed', 'Mixed', 'see https://example.com'),
    ],
  }));
  assert.equal(view.split(link).length - 1, 5);
  assert.doesNotMatch(view, /href="javascript/);
  assert.equal(view.split('<a ').length - 1, 5);
  assert.match(view, /javascript:alert\(1\)/);
});

test('a URL is escaped inside the link', () => {
  const view = renderToString(React.createElement(FieldsView, {
    fields: [text('u', 'U', 'https://example.com/"onmouseover=alert(1)<b>')],
  }));
  assert.ok(view.includes('href="https://example.com/&quot;onmouseover=alert(1)&lt;b&gt;"'));
  assert.ok(!view.includes('<b>'));
});

test('a list of plain values renders as a one-column striped table, not bullets', () => {
  const view = renderToString(React.createElement(FieldsView, {
    fields: [f('expected_scenarios', 'Expected scenarios', 'list', ['wecc_demand_moderate', 'wecc_demand_high'])],
  }));
  assert.doesNotMatch(view, /<ul|<li/);
  assert.match(view, /<table class="table table-sm table-striped mb-0"><tbody><tr><td[^>]*>wecc_demand_moderate<\/td><\/tr><tr><td[^>]*>wecc_demand_high<\/td><\/tr><\/tbody><\/table>/);
});

test('sections have extra space above them', () => {
  const view = renderToString(React.createElement(FieldsView, {
    fields: [f('expected_scenarios', 'Expected scenarios', 'list', ['a'])],
  }));
  assert.match(view, /<details[^>]*class="mt-4"/);
});
