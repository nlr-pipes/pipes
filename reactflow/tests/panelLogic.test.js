import test from 'node:test';
import assert from 'node:assert/strict';

import {
  UPDATE_MESSAGE_SOURCE,
  fillUpdateUrl,
  embedUrl,
  isUpdateMessage,
  updateMessageAction,
  applyRootUpdate,
  entityPkForNode,
  updateUrlForNode,
  stripUiKeys,
  formatScalar,
  buildViewModel,
  humanizeName,
  dateText,
  linkTarget,
  stageBadge,
} from '../src/common/panelLogic.js';

// ---- fixtures mirroring pipes.domain.helpers.entity_form.field_to_dict ----

const f = (name, label, widget, value, extra = {}) => ({
  name,
  label,
  widget,
  value,
  display: extra.display ?? (value === null || value === undefined ? '' : String(value)),
  required: false,
  help: '',
  children: extra.children ?? [],
  rows: extra.rows ?? [],
  choices: extra.choices ?? [],
});

const LONG_DESCRIPTION =
  'Baseline scenario with moderate load growth, a long description that must never be truncated by the panel '
  + 'because the whole point of the structured view is to show the stored text in full, line after line.';

const ownerGroup = f('owner', 'Owner', 'group', null, {
  children: [
    f('email', 'Email', 'text', 'jane.doe@example.gov'),
    f('first_name', 'First name', 'text', 'Jane'),
    f('last_name', 'Last name', 'text', 'Doe'),
  ],
});
ownerGroup.children.forEach((c, i) => { c.value = ['jane.doe@example.gov', 'Jane', 'Doe'][i]; c.display = c.value; });

const scenarioTemplate = [f('name', 'Name', 'text', null), f('description', 'Description', 'textarea', null)];
const scenarios = f('scenarios', 'Scenarios', 'rows', null, {
  children: scenarioTemplate,
  rows: [
    [f('name', 'Name', 'text', 'Baseline'), f('description', 'Description', 'textarea', LONG_DESCRIPTION)],
    [f('name', 'Name', 'text', 'High growth'), f('description', 'Description', 'textarea', null)],
  ],
});

const milestoneRow = (name, due) => [
  f('name', 'Name', 'text', name),
  f('due', 'Due', 'date', due, { display: due }),
  f('done', 'Done', 'checkbox', false, { display: '' }),
  f('notes', 'Notes', 'text', null),
];
const milestoneTemplate = milestoneRow(null, null);
const milestones4 = f('milestones', 'Milestones', 'rows', null, {
  children: milestoneTemplate,
  rows: [
    milestoneRow('Kickoff', '2025-01-15T00:00:00Z'),
    milestoneRow('Draft', '2025-03-01'),
    milestoneRow('Review', '2025-06-01'),
    milestoneRow('Final', '2025-09-30'),
  ],
});
const milestones6 = f('milestones', 'Milestones', 'rows', null, {
  children: milestoneTemplate,
  rows: ['A', 'B', 'C', 'D', 'E', 'F'].map((n) => milestoneRow(n, '2026-01-01')),
});
milestones4.rows[1][2].value = true;

const assumptions = f('assumptions', 'Assumptions', 'list', ['Gas price flat', 'No new tariffs']);
const requirements = f('requirements', 'Requirements', 'dict', { load_growth: 0.02, years: [2025, 2030] });

const projectFields = [
  f('name', 'Name', 'text', 'Grid Study'),
  f('description', 'Description', 'textarea', 'A study.'),
  f('budget', 'Budget', 'number', 0),
  f('active', 'Active', 'checkbox', true),
  f('start', 'Start', 'date', '2025-01-01T00:00:00Z', { display: '2025-01-01' }),
  ownerGroup,
  scenarios,
  milestones4,
  assumptions,
];

const handoffTemplate = [f('target', 'Target', 'text', null), f('dataset', 'Dataset', 'text', null)];
const topology = f('topology', 'Topology', 'rows', null, {
  children: [f('model', 'Model', 'text', null), f('handoffs', 'Handoffs', 'rows', null, { children: handoffTemplate })],
  rows: [
    [
      f('model', 'Model', 'text', 'ReEDS'),
      f('handoffs', 'Handoffs', 'rows', null, {
        children: handoffTemplate,
        rows: [
          [f('target', 'Target', 'text', 'PLEXOS'), f('dataset', 'Dataset', 'text', 'capacity.csv')],
          [f('target', 'Target', 'text', 'dGen'), f('dataset', 'Dataset', 'text', 'adoption.csv')],
        ],
      }),
    ],
    [
      f('model', 'Model', 'text', 'PLEXOS'),
      f('handoffs', 'Handoffs', 'rows', null, { children: handoffTemplate, rows: [] }),
    ],
  ],
});
const runFields = [
  f('name', 'Name', 'text', 'Run 1'),
  f('assumptions', 'Assumptions', 'list', ['Gas price flat']),
  f('scenarios', 'Scenarios', 'list', ['base', 'high']),
  requirements,
  topology,
];

const section = (vm, key) => vm.sections.find((s) => s.key === key);

// ---- URL helpers ----

test('fillUpdateUrl replaces every placeholder and leaves other URLs alone', () => {
  assert.equal(fillUpdateUrl('/project/1/runs/__pk__/update/', 7), '/project/1/runs/7/update/');
  assert.equal(fillUpdateUrl('/a/__pk__/b/__pk__/', '9'), '/a/9/b/9/');
  assert.equal(fillUpdateUrl('/project/1/update/', 7), '/project/1/update/');
});

test('embedUrl appends embed=1 with ? or &', () => {
  assert.equal(embedUrl('/project/1/update/'), '/project/1/update/?embed=1');
  assert.equal(embedUrl('/project/1/update/?x=2'), '/project/1/update/?x=2&embed=1');
});

// ---- message acceptance rule ----

test('isUpdateMessage accepts exactly origin + source + data.source', () => {
  const win = {};
  const ctx = { origin: 'https://pipes.test', source: win };
  const ok = { origin: 'https://pipes.test', source: win, data: { source: UPDATE_MESSAGE_SOURCE, type: 'applied' } };
  assert.equal(UPDATE_MESSAGE_SOURCE, 'pipes-entity-update');
  assert.equal(isUpdateMessage(ok, ctx), true);
  assert.equal(isUpdateMessage({ ...ok, origin: 'https://evil.test' }, ctx), false);
  assert.equal(isUpdateMessage({ ...ok, source: {} }, ctx), false);
  assert.equal(isUpdateMessage({ ...ok, data: { type: 'applied' } }, ctx), false);
  assert.equal(isUpdateMessage({ ...ok, data: { source: 'other' } }, ctx), false);
  assert.equal(isUpdateMessage({ ...ok, data: 'pipes-entity-update' }, ctx), false);
  assert.equal(isUpdateMessage({ ...ok, data: 5 }, ctx), false);
  assert.equal(isUpdateMessage({ ...ok, data: null }, ctx), false);
  assert.equal(isUpdateMessage({ ...ok, data: undefined }, ctx), false);
});

test('isUpdateMessage rejects a missing expected source window and a missing context', () => {
  const data = { source: UPDATE_MESSAGE_SOURCE, type: 'applied' };
  assert.equal(isUpdateMessage({ origin: 'a', source: undefined, data }, { origin: 'a', source: undefined }), false);
  assert.equal(isUpdateMessage({ origin: 'a', source: null, data }, { origin: 'a', source: null }), false);
  assert.equal(isUpdateMessage({ origin: 'a', source: {}, data }, { origin: 'a', source: null }), false);
  assert.doesNotThrow(() => isUpdateMessage({ origin: 'a', source: {}, data }));
  assert.equal(isUpdateMessage({ origin: 'a', source: {}, data }), false);
  assert.equal(isUpdateMessage(undefined), false);
});

// ---- node helpers ----

test('entityPkForNode prefers _entity_pk, then a numeric id, else null', () => {
  assert.equal(entityPkForNode({ id: '__project__', data: { _entity_pk: 133 } }), '133');
  assert.equal(entityPkForNode({ id: '42', data: {} }), '42');
  assert.equal(entityPkForNode({ id: '42' }), '42');
  assert.equal(entityPkForNode({ id: '__run__', data: { _entity_pk: 8 } }), '8');
  assert.equal(entityPkForNode({ id: '42', data: { _entity_pk: 7 } }), '42', 'numeric id beats a stale _entity_pk');
  assert.equal(entityPkForNode({ id: '__run__', data: {} }), null);
  assert.equal(entityPkForNode({ id: 'abc1', data: {} }), null);
  assert.equal(entityPkForNode(null), null);
});

test('entityPkForNode only accepts digit pks from _entity_pk', () => {
  assert.equal(entityPkForNode({ id: '__run__', data: { _entity_pk: '../../x?y' } }), null);
  assert.equal(entityPkForNode({ id: '7', data: { _entity_pk: '../../x?y' } }), '7');
  assert.equal(entityPkForNode({ id: '__run__', data: { _entity_pk: 12 } }), '12');
  assert.equal(entityPkForNode({ id: '__run__', data: { _entity_pk: '12' } }), '12');
  assert.equal(entityPkForNode({ id: '__run__', data: { _entity_pk: '12/../3' } }), null);
});

test('updateUrlForNode ignores inherited keys and non-object url maps', () => {
  const urls = { project_run: '/r/__pk__/update/' };
  ['constructor', 'toString', '__proto__', 'hasOwnProperty'].forEach((type) => {
    assert.equal(updateUrlForNode({ id: '5', type, data: {} }, urls), null);
    assert.equal(updateUrlForNode({ id: '5', type, data: {} }, {}), null);
  });
  assert.equal(updateUrlForNode({ id: '5', type: 'project_run', data: {} }, null), null);
  assert.equal(updateUrlForNode({ id: '5', type: 'project_run', data: {} }, undefined), null);
  assert.equal(updateUrlForNode({ id: '5', type: 'project_run', data: {} }, '/r/__pk__/'), null);
});

test('updateUrlForNode fills the kind template with the node pk', () => {
  const urls = { project: '/project/133/update/', project_run: '/project/133/runs/__pk__/update/' };
  assert.equal(updateUrlForNode({ id: '__project__', type: 'project', data: { _entity_pk: 133 } }, urls), '/project/133/update/');
  assert.equal(updateUrlForNode({ id: '134', type: 'project_run', data: {} }, urls), '/project/133/runs/134/update/');
  assert.equal(updateUrlForNode({ id: '5', type: 'dataset', data: {} }, urls), null);
  assert.equal(updateUrlForNode({ id: '__run__', type: 'project_run', data: {} }, urls), null);
  assert.equal(updateUrlForNode({ id: '5', type: 'project_run', data: {} }, undefined), null);
});

test('updateUrlForNode fills the team template with the team entity pk', () => {
  const urls = { project: '/project/1/update/', team: '/project/1/teams/__pk__/update/' };
  assert.equal(updateUrlForNode({ id: '145', type: 'team', data: {} }, urls), '/project/1/teams/145/update/');
  assert.equal(updateUrlForNode({ id: '145', type: 'team', data: {} }, { project: '/p/' }), null);
});

test('updateUrlForNode fills the model template with the model entity pk', () => {
  const urls = { project_run: '/project/1/runs/__pk__/update/', model: '/project/1/models/__pk__/update/' };
  assert.equal(updateUrlForNode({ id: '210', type: 'model', data: {} }, urls), '/project/1/models/210/update/');
  assert.equal(updateUrlForNode({ id: '210', type: 'model', data: { _entity_pk: 7 } }, urls), '/project/1/models/210/update/');
  assert.equal(updateUrlForNode({ id: '210', type: 'model', data: {} }, { project: '/p/' }), null);
  assert.equal(updateUrlForNode({ id: 'x', type: 'model', data: {} }, urls), null);
});

test('updateUrlForNode fills the model_run template with the model run entity pk', () => {
  const urls = { model: '/project/1/models/__pk__/update/', model_run: '/project/1/model-runs/__pk__/update/' };
  assert.equal(updateUrlForNode({ id: '310', type: 'model_run', data: {} }, urls), '/project/1/model-runs/310/update/');
  assert.equal(updateUrlForNode({ id: '310', type: 'model_run', data: { _entity_pk: 7 } }, urls), '/project/1/model-runs/310/update/');
  assert.equal(updateUrlForNode({ id: '310', type: 'model_run', data: {} }, { model: '/p/__pk__/' }), null);
  assert.equal(updateUrlForNode({ id: 'x', type: 'model_run', data: {} }, urls), null);
});

test('updateUrlForNode fills the dataset template with the dataset entity pk', () => {
  const urls = { model_run: '/project/1/model-runs/__pk__/update/', dataset: '/project/1/datasets/__pk__/update/' };
  assert.equal(updateUrlForNode({ id: '410', type: 'dataset', data: {} }, urls), '/project/1/datasets/410/update/');
  assert.equal(updateUrlForNode({ id: '410', type: 'dataset', data: { _entity_pk: 7 } }, urls), '/project/1/datasets/410/update/');
  assert.equal(updateUrlForNode({ id: '410', type: 'dataset', data: {} }, { model: '/p/__pk__/' }), null);
  assert.equal(updateUrlForNode({ id: 'x', type: 'dataset', data: {} }, urls), null);
});

test('updateUrlForNode fills the task template with the task entity pk', () => {
  const urls = { dataset: '/project/1/datasets/__pk__/update/', task: '/project/1/tasks/__pk__/update/' };
  assert.equal(updateUrlForNode({ id: '520', type: 'task', data: {} }, urls), '/project/1/tasks/520/update/');
  assert.equal(updateUrlForNode({ id: '520', type: 'task', data: { _entity_pk: 7 } }, urls), '/project/1/tasks/520/update/');
  assert.equal(updateUrlForNode({ id: '520', type: 'task', data: {} }, { model: '/p/__pk__/' }), null);
  assert.equal(updateUrlForNode({ id: 'x', type: 'task', data: {} }, urls), null);
});

test('stripUiKeys drops only top-level underscore keys', () => {
  const src = { name: 'x', _entity_pk: 3, nested: { _keep: 1 }, list: [{ _a: 1 }] };
  const out = stripUiKeys(src);
  assert.deepEqual(out, { name: 'x', nested: { _keep: 1 }, list: [{ _a: 1 }] });
  assert.ok('_entity_pk' in src);
  assert.deepEqual(stripUiKeys(null), {});
});

// ---- formatScalar ----

test('formatScalar', () => {
  assert.equal(formatScalar(f('a', 'A', 'text', null)), '—');
  assert.equal(formatScalar(f('a', 'A', 'text', '')), '—');
  assert.equal(formatScalar({ widget: 'text' }), '—');
  assert.equal(formatScalar(undefined), '—');
  assert.equal(formatScalar(f('a', 'A', 'text', 'hi')), 'hi');
  assert.equal(formatScalar(f('a', 'A', 'number', 0)), '0');
  assert.equal(formatScalar(f('a', 'A', 'number', 3.5, { display: '3.5' })), '3.5');
  assert.equal(formatScalar(f('a', 'A', 'date', '2025-01-15T00:00:00Z', { display: '' })), '2025-01-15');
  assert.equal(formatScalar(f('a', 'A', 'checkbox', true, { display: '' })), 'Yes');
  assert.equal(formatScalar(f('a', 'A', 'checkbox', false, { display: '' })), 'No');
  assert.equal(formatScalar(f('a', 'A', 'checkbox', null)), '—');
  assert.equal(formatScalar({ widget: 'text', value: 12 }), '12');
  assert.equal(formatScalar({ widget: 'text', value: 'raw', display: 'shown' }), 'shown');
});

test('formatScalar reads a list, dictionary or boolean in a scalar field like the detail page', () => {
  // `display` carries the descriptor's Python repr, which the panel never shows.
  const odd = (widget, value, display) => formatScalar(f('a', 'A', widget, value, { display }));
  assert.equal(odd('text', ['a', 'b'], "['a', 'b']"), 'a, b');
  assert.equal(odd('text', { k: 1, j: 'x' }, "{'k': 1, 'j': 'x'}"), 'k: 1, j: x');
  assert.equal(odd('text', true, 'True'), 'Yes');
  assert.equal(odd('text', false, 'False'), 'No');
  assert.equal(odd('textarea', ['a', ['b', 'c']], "['a', ['b', 'c']]"), 'a, b, c');
  assert.equal(odd('text', { k: [1, 2], n: { x: true } }, 'repr'), 'k: 1, 2, n: x: Yes');
  assert.equal(odd('number', [1, 2.5], '[1, 2.5]'), '1, 2.5');
  assert.equal(odd('date', ['2025-01-15'], "['2025-01-15']"), '2025-01-15');
  assert.equal(odd('select', ['x'], "['x']"), 'x');
  assert.equal(odd('text', [], '[]'), '');
  assert.equal(odd('text', [null, 'a'], "[None, 'a']"), 'None, a');
  assert.equal(odd('checkbox', ['a'], ''), 'Yes');
  assert.equal(odd('text', 'plain', 'plain'), 'plain');
});

test('formatScalar shows a midnight timestamp as the date and any other date text whole', () => {
  const date = (value) => formatScalar(f('a', 'A', 'date', value, { display: '' }));
  assert.equal(date('2025-01-15T00:00:00Z'), '2025-01-15');
  assert.equal(date('2025-01-15T00:00:00'), '2025-01-15');
  assert.equal(date('2025-01-15 00:00'), '2025-01-15');
  assert.equal(date('2025-01-15T00:00:00+00:00'), '2025-01-15');
  assert.equal(date('2025-01-15'), '2025-01-15');
  assert.equal(date('2025-01-15T10:30:00Z'), '2025-01-15T10:30:00Z');
  assert.equal(date('2025-01-15T00:00:01Z'), '2025-01-15T00:00:01Z');
  assert.equal(date('next spring'), 'next spring');
  assert.equal(date('Jan 15, 2025 and later'), 'Jan 15, 2025 and later');
  assert.equal(date(20250115), '20250115');
  assert.equal(dateText('2025-01-15T00:00:00.000Z'), '2025-01-15');
});

test('humanizeName turns a field name into a readable label', () => {
  assert.equal(humanizeName('scheduled_start'), 'Scheduled start');
  assert.equal(humanizeName('scenario_mappings'), 'Scenario mappings');
  assert.equal(humanizeName('registration_author'), 'Registration author');
  assert.equal(humanizeName('name'), 'Name');
  assert.equal(humanizeName('already Fine_Case'), 'Already Fine Case');
  assert.equal(humanizeName(undefined, 'Fallback'), 'Fallback');
  assert.equal(humanizeName('', 'Fallback'), 'Fallback');
});

test('every label of the view model comes from the field name, not the schema title', () => {
  const vm = buildViewModel([
    f('scheduled_start', 'scheduled_start', 'date', '2026-03-01'),
    f('previous_version', 'name of previous version of dataset path', 'text', 'v1'),
    f('registration_author', 'x', 'group', null, {
      children: [
        f('first_name', 'x', 'text', 'Jane'),
        f('home_address', 'x', 'group', null, { children: [f('street_name', 'x', 'text', 'Main')] }),
      ],
    }),
    f('scenario_mappings', 'x', 'rows', null, {
      children: [f('scenario_name', 'x', 'text', null), f('scenario_tags', 'x', 'list', null)],
      rows: [[f('scenario_name', 'x', 'text', 'Base'), f('scenario_tags', 'x', 'list', ['a'])]],
    }),
    f('topology_rows', 'x', 'rows', null, {
      children: [f('inner_group', 'x', 'group', null, { children: [f('inner_field', 'x', 'text', null)] })],
      rows: [[f('inner_group', 'x', 'group', null, { children: [f('inner_field', 'x', 'text', 'v')] })]],
    }),
    f('requirements', 'x', 'dict', { load_growth: 0.02 }),
  ]);
  assert.deepEqual(vm.overview.map((r) => r.label), ['Scheduled start', 'Previous version']);
  assert.equal(section(vm, 'registration_author').label, 'Registration author');
  assert.deepEqual(section(vm, 'registration_author').pairs, [
    { label: 'First name', text: 'Jane' },
    { label: 'Home address: Street name', text: 'Main' },
  ]);
  assert.equal(section(vm, 'scenario_mappings').label, 'Scenario mappings');
  assert.deepEqual(section(vm, 'scenario_mappings').columns, ['Scenario name', 'Scenario tags']);
  assert.deepEqual(section(vm, 'topology_rows').rows, [['Inner field: v']]);
  // The keys of a stored dict are data and stay as stored.
  assert.deepEqual(section(vm, 'requirements').pairs, [{ label: 'load_growth', text: '0.02' }]);
});

test('a descriptor without a name keeps its label', () => {
  assert.deepEqual(buildViewModel([{ label: 'Plain', widget: 'text', value: 'v' }]).overview, [
    { label: 'Plain', text: 'v' },
  ]);
});

test('linkTarget accepts only a single http(s) URL', () => {
  assert.equal(linkTarget('https://github.com/nrel/pipes'), 'https://github.com/nrel/pipes');
  assert.equal(linkTarget('http://example.com'), 'http://example.com');
  assert.equal(linkTarget('  https://example.com/a?b=1  '), 'https://example.com/a?b=1');
  for (const text of [
    'javascript:alert(1)', 'data:text/html,hi', 'ftp://example.com', '//example.com', 'example.com',
    'see https://example.com', 'https://example.com and more', 'https://', 'https://a.com\nb', '', '—', null, undefined, 5,
    ['https://example.com'],
  ]) {
    assert.equal(linkTarget(text), '', String(text));
  }
});

// ---- buildViewModel ----

test('a select field is an Overview row in schema order, not a section', () => {
  const STATUS = ['PENDING', 'RUNNING', 'SUCCESS', 'FAILURE'];
  const vm = buildViewModel([
    f('name', 'Name', 'text', 'QAQC'),
    f('status', 'Status', 'select', 'RUNNING', { choices: STATUS }),
    f('notes', 'Notes', 'text', 'n'),
    f('done', 'Done', 'select', null, { choices: STATUS }),
  ]);
  assert.deepEqual(vm.overview, [
    { label: 'Name', text: 'QAQC' },
    { label: 'Status', text: 'RUNNING' },
    { label: 'Notes', text: 'n' },
    { label: 'Done', text: '—' },
  ]);
  assert.deepEqual(vm.sections, []);
  assert.equal(formatScalar(f('s', 'S', 'select', 'FAILURE', { choices: STATUS })), 'FAILURE');
});

test('overview holds scalar fields in schema order', () => {
  const vm = buildViewModel(projectFields);
  assert.deepEqual(vm.overview, [
    { label: 'Name', text: 'Grid Study' },
    { label: 'Description', text: 'A study.' },
    { label: 'Budget', text: '0' },
    { label: 'Active', text: 'Yes' },
    { label: 'Start', text: '2025-01-01' },
  ]);
  assert.deepEqual(vm.sections.map((s) => s.key), ['owner', 'scenarios', 'milestones', 'assumptions']);
});

test('group becomes a complete pairs section', () => {
  const owner = section(buildViewModel(projectFields), 'owner');
  assert.equal(owner.kind, 'pairs');
  assert.equal(owner.label, 'Owner');
  assert.deepEqual(owner.pairs, [
    { label: 'Email', text: 'jane.doe@example.gov' },
    { label: 'First name', text: 'Jane' },
    { label: 'Last name', text: 'Doe' },
  ]);
  assert.equal(owner.count, 3);
  assert.equal(owner.collapsed, false);
});

test('a single nested object (group) has no item-count badge; collections do', () => {
  const vm = buildViewModel(projectFields);
  assert.equal(section(vm, 'owner').showCount, false);
  ['scenarios', 'milestones', 'assumptions'].forEach((key) => {
    assert.notEqual(section(vm, key).showCount, false, key);
  });
});

test('nested groups are flattened as Parent: Child', () => {
  const nested = f('contact', 'Contact', 'group', null, {
    children: [
      f('name', 'Name', 'text', 'Jo'),
      f('address', 'Address', 'group', null, { children: [f('city', 'City', 'text', 'Golden'), f('zip', 'Zip', 'text', null)] }),
    ],
  });
  const s = section(buildViewModel([nested]), 'contact');
  assert.deepEqual(s.pairs, [
    { label: 'Name', text: 'Jo' },
    { label: 'Address: City', text: 'Golden' },
    { label: 'Address: Zip', text: '—' },
  ]);
});

test('rows become a table with full text and the blank template row ignored', () => {
  const s = section(buildViewModel(projectFields), 'scenarios');
  assert.equal(s.kind, 'table');
  assert.deepEqual(s.columns, ['Name', 'Description']);
  assert.equal(s.rows.length, 2);
  assert.deepEqual(s.rows[0], ['Baseline', LONG_DESCRIPTION]);
  assert.deepEqual(s.rows[1], ['High growth', '—']);
  assert.equal(s.count, 2);
});

test('table cells format dates and checkboxes', () => {
  const s = section(buildViewModel(projectFields), 'milestones');
  assert.deepEqual(s.columns, ['Name', 'Due', 'Done', 'Notes']);
  assert.deepEqual(s.rows[0], ['Kickoff', '2025-01-15', 'No', '—']);
  assert.deepEqual(s.rows[1], ['Draft', '2025-03-01', 'Yes', '—']);
});

test('collapsed follows the more-than-5 rule', () => {
  const four = section(buildViewModel([milestones4]), 'milestones');
  assert.equal(four.count, 4);
  assert.equal(four.collapsed, false);
  const six = section(buildViewModel([milestones6]), 'milestones');
  assert.equal(six.count, 6);
  assert.equal(six.collapsed, true);
  const five = f('m', 'M', 'rows', null, { children: milestoneTemplate, rows: milestones6.rows.slice(0, 5) });
  assert.equal(section(buildViewModel([five]), 'm').collapsed, false);
});

test('list becomes list items', () => {
  const vm = buildViewModel(runFields);
  const s = section(vm, 'assumptions');
  assert.equal(s.kind, 'list');
  assert.deepEqual(s.items, ['Gas price flat']);
  assert.deepEqual(section(vm, 'scenarios').items, ['base', 'high']);
  assert.equal(section(vm, 'scenarios').count, 2);
  assert.deepEqual(section(buildViewModel([f('l', 'L', 'list', null)]), 'l').items, []);
});

test('dict becomes pairs with nested arrays joined', () => {
  const s = section(buildViewModel(runFields), 'requirements');
  assert.equal(s.kind, 'pairs');
  assert.deepEqual(s.pairs, [
    { label: 'load_growth', text: '0.02' },
    { label: 'years', text: '2025, 2030' },
  ]);
  assert.equal(s.count, 2);
});

test('json and readonly values: array, scalar, nested object', () => {
  const vm = buildViewModel([
    f('arr', 'Arr', 'json', ['a', 'b']),
    f('num', 'Num', 'json', 7),
    f('obj', 'Obj', 'readonly', { outer: { inner: 1 }, flag: true, none: null }),
    f('empty', 'Empty', 'readonly', null),
  ]);
  assert.deepEqual(section(vm, 'arr'), { key: 'arr', label: 'Arr', kind: 'list', items: ['a', 'b'], count: 2, collapsed: false });
  assert.deepEqual(section(vm, 'num').kind, 'text');
  assert.equal(section(vm, 'num').text, '7');
  assert.deepEqual(section(vm, 'obj').pairs, [
    { label: 'outer', text: 'inner: 1' },
    { label: 'flag', text: 'Yes' },
    { label: 'none', text: '—' },
  ]);
  assert.equal(section(vm, 'empty').text, '—');
});

test('topology table cell contains the nested handoff text', () => {
  const s = section(buildViewModel(runFields), 'topology');
  assert.equal(s.kind, 'table');
  assert.deepEqual(s.columns, ['Model', 'Handoffs']);
  assert.equal(s.rows[0][0], 'ReEDS');
  const cell = s.rows[0][1];
  assert.ok(cell.includes('Target: PLEXOS'));
  assert.ok(cell.includes('Dataset: capacity.csv'));
  assert.ok(cell.includes('Target: dGen'));
  assert.ok(cell.includes('Dataset: adoption.csv'));
  assert.ok(cell.split('\n').length >= 2);
  assert.equal(s.rows[1][1], '—');
});

test('a nested group cell is multi-line label: value text', () => {
  const t = f('people', 'People', 'rows', null, {
    children: [f('who', 'Who', 'group', null, { children: [f('first', 'First', 'text', null)] })],
    rows: [[f('who', 'Who', 'group', null, { children: [f('first', 'First', 'text', 'Jane'), f('last', 'Last', 'text', 'Doe')] })]],
  });
  assert.equal(section(buildViewModel([t]), 'people').rows[0][0], 'First: Jane\nLast: Doe');
});

test('view model never exposes underscore keys and tolerates empty input', () => {
  const vm = buildViewModel([...projectFields, ...runFields]);
  assert.ok(!JSON.stringify(vm).includes('"_'));
  assert.deepEqual(buildViewModel([]), { overview: [], sections: [] });
  assert.deepEqual(buildViewModel(undefined), { overview: [], sections: [] });
});

// ---- drawer message handling ----

test('updateMessageAction maps trusted messages to actions and ignores everything else', () => {
  const win = {};
  const ctx = { origin: 'https://pipes.test', source: win };
  const msg = (data, over = {}) => ({ origin: 'https://pipes.test', source: win, data: { source: UPDATE_MESSAGE_SOURCE, ...data }, ...over });
  const meta = { name: 'P', scenarios: [] };

  assert.deepEqual(updateMessageAction(msg({ type: 'applied', entityPk: 7, metadata: meta }), ctx),
    { type: 'applied', entityPk: 7, metadata: meta });
  assert.deepEqual(updateMessageAction(msg({ type: 'cancel' }), ctx), { type: 'cancel' });

  // untrusted: wrong origin / window / source tag
  assert.equal(updateMessageAction(msg({ type: 'cancel' }, { origin: 'https://evil.test' }), ctx), null);
  assert.equal(updateMessageAction(msg({ type: 'cancel' }, { source: {} }), ctx), null);
  assert.equal(updateMessageAction({ origin: ctx.origin, source: win, data: { type: 'cancel' } }, ctx), null);
  // trusted but malformed or unknown
  assert.equal(updateMessageAction(msg({ type: 'applied', metadata: meta }), ctx), null);
  assert.equal(updateMessageAction(msg({ type: 'applied', entityPk: 7 }), ctx), null);
  assert.equal(updateMessageAction(msg({ type: 'applied', entityPk: 7, metadata: [1] }), ctx), null);
  assert.equal(updateMessageAction(msg({ type: 'applied', entityPk: 7, metadata: null }), ctx), null);
  assert.equal(updateMessageAction(msg({ type: 'other' }), ctx), null);
  assert.equal(updateMessageAction(msg({ type: 'cancel' }), { origin: ctx.origin, source: undefined }), null);
});

test('applyRootUpdate replaces the root metadata for the same entity and keeps _entity_pk', () => {
  const root = { name: 'Old', title: 'Old title', _entity_pk: 133 };
  const next = applyRootUpdate(root, '133', { name: 'New', _internal: 'x' });
  assert.deepEqual(next, { name: 'New', _entity_pk: 133 });
  assert.deepEqual(root, { name: 'Old', title: 'Old title', _entity_pk: 133 }, 'input is not mutated');
  assert.equal(applyRootUpdate(root, 133, { name: 'N' })._entity_pk, 133);
});

test('applyRootUpdate leaves the root alone for another entity or a missing root', () => {
  const root = { name: 'Old', _entity_pk: 133 };
  assert.equal(applyRootUpdate(root, 999, { name: 'New' }), root);
  assert.equal(applyRootUpdate(null, 1, { name: 'x' }), null);
  assert.equal(applyRootUpdate(undefined, 1, { name: 'x' }), undefined);
});

// ---- stageBadge ----

test('stageBadge: grey Planning, blue In Progress, green Complete', () => {
  assert.deepEqual(stageBadge('planning', 'Planning'), { text: 'Planning', background: '#626D72', color: '#fff' });
  assert.deepEqual(stageBadge('in_progress', 'In Progress'), { text: 'In Progress', background: '#0079C2', color: '#fff' });
  assert.deepEqual(stageBadge('complete', 'Complete'), { text: 'Complete', background: '#7DA544', color: '#fff' });
});

test('stageBadge: the server label wins, a missing label falls back to the stage name', () => {
  assert.equal(stageBadge('complete', 'Done').text, 'Done');
  assert.equal(stageBadge('in_progress').text, 'In Progress');
  assert.equal(stageBadge('in_progress', '').text, 'In Progress');
});

test('stageBadge: no badge for a missing or unknown stage', () => {
  assert.equal(stageBadge(null, null), null);
  assert.equal(stageBadge(undefined), null);
  assert.equal(stageBadge('', ''), null);
  assert.equal(stageBadge('archived', 'Archived'), null);
  assert.equal(stageBadge('toString', 'x'), null);
  assert.equal(stageBadge(5, 'x'), null);
});
