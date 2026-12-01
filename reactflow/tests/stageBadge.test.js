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
const StageBadge = load(path.join(SRC, 'StageBadge.jsx')).default;

const render = (props) => renderToString(React.createElement(StageBadge, props));

test('each stage renders its label with its colour', () => {
  const planning = render({ stage: 'planning', label: 'Planning' });
  assert.match(planning, /data-stage="planning"/);
  assert.match(planning, />Planning</);
  assert.match(planning, /background:#626D72/);

  const progress = render({ stage: 'in_progress', label: 'In Progress' });
  assert.match(progress, /data-stage="in_progress"/);
  assert.match(progress, />In Progress</);
  assert.match(progress, /background:#0079C2/);

  const done = render({ stage: 'complete', label: 'Complete' });
  assert.match(done, /data-stage="complete"/);
  assert.match(done, />Complete</);
  assert.match(done, /background:#7DA544/);
});

test('the badge is a rounded Bootstrap badge', () => {
  assert.match(render({ stage: 'complete', label: 'Complete' }), /class="badge ms-2"/);
});

test('no badge for an entity without a stage', () => {
  assert.equal(render({ stage: null, label: null }), '');
  assert.equal(render({}), '');
  assert.equal(render({ stage: 'unknown', label: 'x' }), '');
});

test('the label is escaped', () => {
  const html = render({ stage: 'complete', label: '<script>alert(1)</script>' });
  assert.doesNotMatch(html, /<script>/);
  assert.match(html, /&lt;script&gt;/);
});
