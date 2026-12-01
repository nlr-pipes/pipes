import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

import { transformSync } from '@babel/core';

// Compile the component with Babel (CommonJS) and render the portal-free shell on the server.
// The portal, the window listeners and the iframe's postMessage round trip are not covered here.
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
const { DrawerShell, DRAWER_Z_INDEX } = load(path.join(SRC, 'EditDrawer.jsx'));

const html = renderToString(
  React.createElement(DrawerShell, {
    title: 'Edit Project: <b>Grid</b>',
    url: '/project/5/update/',
    iframeRef: { current: null },
    onClose: () => {},
  }),
);

test('iframe loads the embed url and has a title', () => {
  assert.match(html, /<iframe[^>]*src="\/project\/5\/update\/\?embed=1"/);
  assert.match(html, /<iframe[^>]*title="Edit Project: &lt;b&gt;Grid&lt;\/b&gt;"/);
});

test('close button, dialog role and square, full-height, right-docked drawer', () => {
  assert.match(html, /<button[^>]*aria-label="Close"/);
  assert.match(html, /role="dialog"/);
  assert.match(html, /aria-modal="true"/);
  assert.match(html, /width:min\(1100px, 94vw\)/);
  assert.match(html, /height:100vh/);
  assert.match(html, /right:0/);
  assert.match(html, /border-radius:0/);
});

test('backdrop and drawer sit above the site chrome and Bootstrap modals', () => {
  assert.ok(DRAWER_Z_INDEX > 1055);
  assert.match(html, new RegExp(`z-index:${DRAWER_Z_INDEX}`));
  assert.match(html, new RegExp(`z-index:${DRAWER_Z_INDEX + 1}`));
});

test('title is escaped, never markup', () => {
  assert.ok(!html.includes('<b>Grid</b>'));
});
