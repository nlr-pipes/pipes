// Pure, DOM-free logic for the entity panel and the embedded update drawer.
// No React and no browser globals here, so it runs under `node --test`.

export const UPDATE_MESSAGE_SOURCE = 'pipes-entity-update';

const EMPTY = '—';
const SCALAR_WIDGETS = new Set(['text', 'textarea', 'number', 'date', 'checkbox', 'select']);
const COLLAPSE_ABOVE = 5;

// ---- URLs and messages ----

export function fillUpdateUrl(template, pk) {
  return String(template).split('__pk__').join(String(pk));
}

export function embedUrl(url) {
  return `${url}${url.includes('?') ? '&' : '?'}embed=1`;
}

export function isUpdateMessage(event, { origin, source } = {}) {
  // No expected window (iframe unmounted): nothing can be trusted, even a matching null/undefined source.
  if (!source) return false;
  if (!event || event.origin !== origin || event.source !== source) return false;
  const data = event.data;
  return data !== null && typeof data === 'object' && data.source === UPDATE_MESSAGE_SOURCE;
}

// What the host page should do with a window message from the update drawer's iframe:
// `null` (ignore), `{type: 'cancel'}` or `{type: 'applied', entityPk, metadata}`.
export function updateMessageAction(event, context) {
  if (!isUpdateMessage(event, context)) return null;
  const { type, entityPk, metadata } = event.data;
  if (type === 'cancel') return { type: 'cancel' };
  if (type !== 'applied') return null;
  const hasPk = entityPk !== undefined && entityPk !== null && entityPk !== '';
  const hasMetadata = metadata !== null && typeof metadata === 'object' && !Array.isArray(metadata);
  return hasPk && hasMetadata ? { type: 'applied', entityPk, metadata } : null;
}

// ---- nodes ----

const DIGITS = /^\d+$/;

export function entityPkForNode(node) {
  if (!node) return null;
  // A numeric node id is authoritative for canvas nodes; the default root nodes ('__project__',
  // '__run__') have no numeric id and carry the pk in `_entity_pk`.
  const id = node.id === undefined || node.id === null ? '' : String(node.id);
  if (DIGITS.test(id)) return id;
  const pk = node.data?._entity_pk;
  return pk !== undefined && pk !== null && DIGITS.test(String(pk)) ? String(pk) : null;
}

export function updateUrlForNode(node, updateUrls) {
  const type = node?.type;
  if (!updateUrls || typeof updateUrls !== 'object' || !Object.hasOwn(updateUrls, type)) return null;
  const template = updateUrls[type];
  if (!template || typeof template !== 'string') return null;
  const pk = entityPkForNode(node);
  return pk === null ? null : fillUpdateUrl(template, pk);
}

export function stripUiKeys(obj) {
  const out = {};
  Object.keys(obj || {}).forEach((key) => {
    if (!key.startsWith('_')) out[key] = obj[key];
  });
  return out;
}

// Root (default-node) metadata after an applied update: the new metadata replaces the old one and
// keeps the root's own `_entity_pk`; an update to any other entity leaves the root unchanged.
export function applyRootUpdate(rootMeta, entityPk, metadata) {
  if (!rootMeta || String(entityPk) !== String(rootMeta._entity_pk)) return rootMeta;
  return { ...stripUiKeys(metadata), _entity_pk: rootMeta._entity_pk };
}

// ---- stage badge ----

// Planning grey, In Progress blue, Complete green (the same colours as the server-rendered badge).
const STAGE_BADGES = {
  planning: { text: 'Planning', background: '#626D72', color: '#fff' },
  in_progress: { text: 'In Progress', background: '#0079C2', color: '#fff' },
  complete: { text: 'Complete', background: '#7DA544', color: '#fff' },
};

// {text, background, color} for a stage from the descriptor payload, or null when the entity has no
// stage (a team) or the stage is unknown. `label` is the server's `stage_label`.
export function stageBadge(stage, label) {
  if (typeof stage !== 'string' || !Object.hasOwn(STAGE_BADGES, stage)) return null;
  const badge = STAGE_BADGES[stage];
  return { ...badge, text: typeof label === 'string' && label ? label : badge.text };
}

// ---- formatting ----

const isEmpty = (v) => v === null || v === undefined || v === '';

// Labels come from the field NAME, never from the schema title: `scheduled_start` -> `Scheduled start`.
export function humanizeName(name, fallback = '') {
  const text = name ? String(name).replace(/_/g, ' ').trim() : '';
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : fallback;
}

const labelOf = (field) => humanizeName(field.name, field.label || '');

// A bare date or a midnight timestamp reads as the date; any other text is shown whole (as in Python's `date_text`).
const MIDNIGHT_DATE = /^(\d{4}-\d{2}-\d{2})(?:[T ]00:00(?::00(?:\.0+)?)?(?:Z|[+-]00:?00)?)?$/;

export function dateText(value) {
  const match = MIDNIGHT_DATE.exec(value);
  return match ? match[1] : value;
}

// The trimmed text when `text` is a single http(s) URL (no whitespace inside), else ''. No other scheme is linked.
const URL_VALUE = /^https?:\/\/\S+$/i;

export function linkTarget(text) {
  if (typeof text !== 'string') return '';
  const trimmed = text.trim();
  return URL_VALUE.test(trimmed) ? trimmed : '';
}

// Readable text for a value a scalar field cannot hold (mirrors Python's `entity_view._text`):
// lists join their items with ', ', dictionaries read `key: value, ...`, booleans read Yes/No.
function oddValueText(value) {
  if (value === null || value === undefined) return 'None';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (Array.isArray(value)) return value.map(oddValueText).join(', ');
  if (typeof value === 'object') {
    return Object.keys(value)
      .map((key) => `${key}: ${oddValueText(value[key])}`)
      .join(', ');
  }
  return String(value);
}

export function formatScalar(field) {
  if (!field || isEmpty(field.value)) return EMPTY;
  const { widget, value, display } = field;
  if (widget === 'checkbox') return value ? 'Yes' : 'No';
  // Not what the schema allows: show it readably, not as the descriptor's Python repr.
  if (typeof value === 'boolean' || (typeof value === 'object' && value !== null)) {
    return oddValueText(value);
  }
  if (widget === 'date') return typeof value === 'string' ? dateText(value) : String(value);
  return isEmpty(display) ? String(value) : String(display);
}

// Recursively format a raw stored value (dict/json/readonly content). Nothing is truncated.
function formatValue(value) {
  if (isEmpty(value)) return EMPTY;
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (Array.isArray(value)) return value.length ? value.map(formatValue).join(', ') : EMPTY;
  if (typeof value === 'object') {
    const keys = Object.keys(value);
    return keys.length ? keys.map((k) => `${k}: ${formatValue(value[k])}`).join('\n') : EMPTY;
  }
  return String(value);
}

function listItems(value) {
  return Array.isArray(value) ? value.map(formatValue) : [];
}

// ---- field tree -> display text ----

// Text for one field as a pair value or table cell; nested groups/rows become multi-line `label: value` text.
function fieldText(field) {
  switch (field.widget) {
    case 'group':
      return linesOrEmpty((field.children || []).map(labelledLine));
    case 'rows':
      return linesOrEmpty((field.rows || []).map((row) => row.map(labelledLine).join(', ')));
    case 'list':
      return listItems(field.value).join(', ') || EMPTY;
    case 'dict':
    case 'json':
    case 'readonly':
      return formatValue(field.value);
    default:
      return formatScalar(field);
  }
}

function labelledLine(field) {
  return `${labelOf(field)}: ${fieldText(field)}`;
}

function linesOrEmpty(lines) {
  return lines.length ? lines.join('\n') : EMPTY;
}

// Flatten a group's children into pairs; a nested group is flattened as `Parent: Child`.
function groupPairs(children, prefix = '') {
  const pairs = [];
  (children || []).forEach((child) => {
    const label = `${prefix}${labelOf(child)}`;
    if (child.widget === 'group') {
      pairs.push(...groupPairs(child.children, `${label}: `));
    } else {
      pairs.push({ label, text: fieldText(child) });
    }
  });
  return pairs;
}

function objectPairs(value) {
  return Object.keys(value).map((key) => ({ label: key, text: formatValue(value[key]) }));
}

function makeSection(field, kind, count, extra) {
  return {
    key: field.name,
    label: labelOf(field),
    kind,
    ...extra,
    count,
    collapsed: count > COLLAPSE_ABOVE,
  };
}

function buildSection(field) {
  switch (field.widget) {
    case 'group': {
      const pairs = groupPairs(field.children);
      // One nested object, not a collection: its field count is not an item count, so no badge.
      return makeSection(field, 'pairs', pairs.length, { pairs, showCount: false });
    }
    case 'rows': {
      const rows = (field.rows || []).map((row) => row.map(fieldText));
      const header = (field.children && field.children.length ? field.children : (field.rows || [])[0]) || [];
      return makeSection(field, 'table', rows.length, { columns: header.map(labelOf), rows });
    }
    case 'list': {
      const items = listItems(field.value);
      return makeSection(field, 'list', items.length, { items });
    }
    default: {
      // dict | json | readonly: the raw stored value, shown in full.
      const { value } = field;
      if (Array.isArray(value)) {
        const items = listItems(value);
        return makeSection(field, 'list', items.length, { items });
      }
      if (value !== null && typeof value === 'object') {
        const pairs = objectPairs(value);
        return makeSection(field, 'pairs', pairs.length, { pairs });
      }
      return makeSection(field, 'text', isEmpty(value) ? 0 : 1, { text: formatValue(value) });
    }
  }
}

export function buildViewModel(fields) {
  const overview = [];
  const sections = [];
  (fields || []).forEach((field) => {
    if (SCALAR_WIDGETS.has(field.widget)) {
      overview.push({ label: labelOf(field), text: formatScalar(field) });
    } else {
      sections.push(buildSection(field));
    }
  });
  return { overview, sections };
}
