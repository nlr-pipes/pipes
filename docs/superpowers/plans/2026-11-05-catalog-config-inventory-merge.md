# Catalog Model/Dataset Page Merge: Configs-in-Flight + Inventory Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Merge the catalog-destined `ConfigRecord` list into `CatalogModelListView`/`CatalogDatasetListView`, so each page shows two sections — Configs in Flight (DRAFT/VALIDATED configs for that kind) and Inventory (all visible `CatalogItem`s of that kind, regardless of curation status, with per-catalog curation chips and a global public-approval badge) — and retire the standalone `/catalog/configs/` page.

**Architecture:** Each list view gains a second queryset (catalog-scoped `ConfigRecord`s filtered by `context_kind`) alongside its existing `get_visible_catalog_items(curated_only=False)` call, plus two new helper functions (model-name extraction from raw config content; per-item curation-chip aggregation) shared by both kinds via a common module. Templates gain a "Configs in Flight" table (rowspan-grouped by config) above the existing item table, which drops its curation gate and gains two new columns.

**Tech Stack:** Django 5 (templates, class-based views), existing test stack (`docker compose exec app python manage.py test ... --settings pipes.settings.local`).

**Spec:** `docs/superpowers/specs/2026-11-05-catalog-config-inventory-merge-design.md`

## Global Constraints

- Inventory visibility is RBAC-binding-based, not curation-status-based: use `get_visible_catalog_items(user, kind, curated_only=False, require_approved_public=not user.is_authenticated)`.
- Configs-in-Flight only shows `status in (DRAFT, VALIDATED)` — SUBMITTED configs vanish immediately, no transitional display.
- Configs-in-Flight queryset visibility reuses `ConfigRecordListView.get_queryset`'s exact binding logic (`UserResourceBinding`/`GroupResourceBinding` directly on `ConfigRecord`, no entity/catalog fallback) — do not substitute `get_visible_catalog_items` for this section.
- Filter by `is_catalog=True` and `context_kind='catalog_model'` (models page) / `context_kind='catalog_dataset'` (datasets page) — these are the literal values `ConfigRecordCreateView` stores for configs created via the catalog list's "+ New" button.
- One row per model/dataset **inside** a config (extracted from raw parsed content), not one row per `ConfigRecord`; rows from the same config share one rowspan block for Config/Status/Family/Created By/Created/Action.
- Model names: read `display_name or name` from each entry under `catalog_models` (models) / `catalog_datasets` (datasets) in `parse_config_content(record.data, record.format)` output; IFAC family may use `tools`/`datasets` keys as fallback before the default keys.
- Per-row parse failure must not break the page for other viewers: wrap extraction per-record in try/except; on a genuine parse failure (content doesn't parse, as opposed to a merely missing/empty models key), show one row with an "Unable to parse" indicator, falling back to `ConfigRecord.name`.
- "Edit / Submit →" action is Contributor+ gated (`user.is_superuser or user_has_role_on_object(user, record, min_level=2)`) — hidden (not disabled) for Viewer-level users.
- No pagination on either section.
- Inventory row's "Public" badge ("Approved public" / dash) reflects `CatalogItem.approved_public` (global, one per item) — shown once, separate from the per-catalog curation chips.
- Inventory row's "Catalogs & Curation Status" column lists one chip per `CatalogCurationItem.objects.filter(item=item).select_related('catalog')` row, each showing catalog name (linking to it) + that catalog's `status` badge (Uncurated/In Curation/Curated). Zero rows → "Not added to any catalog yet".
- Retire `catalog_config_record_list`/`catalog_config_record_create`/`catalog_config_record_update`/`catalog_config_record_delete` URLs and the `ConfigRecordListView`'s catalog-section usage; `myproject_config_record_list` and friends are untouched.
- Update ADR table (`docs/claude/04-adrs-table.md`) and module docs (`docs/claude/02-project-modules.md`) per CLAUDE.md §5, including correcting the stale `approved_public` location note on ADR 0020.

## Review Focus

- A config with zero extractable model/dataset names (empty `catalog_models`/`catalog_datasets` list, or a key that parses to something other than a list) — must still render one row (falling back to `ConfigRecord.name`), not disappear or crash.
- A `CatalogItem` whose `entity_version.metadata` is missing the `type`/`data_format` key entirely — Inventory row's type/format badge must render as a dash, not throw a `KeyError`/`AttributeError` (mirrors existing `meta.type|default:""` template behavior, but any new Python-side extraction must match).
- A Viewer-level user who is binding-visible to a `ConfigRecord` but below Contributor — must see the row with no "Edit / Submit →" link, not a link that 403s on click, and not an absent row.
- An IFAC-family config whose raw content uses `tools`/`datasets` keys instead of `catalog_models`/`catalog_datasets` — name extraction must still find the model/dataset entries, not silently show zero names.
- Two configs with the same contained model name but different `ConfigRecord.pk` — must render as two independent rowspan blocks (not merged/deduplicated), since rowspan grouping is per-`ConfigRecord`, not per-name.

---

## File Structure

- Create: `pipes/catalog/config_intake.py` — shared helpers: `extract_model_names(record) -> list[str]` (and dataset variant via a `kind` param), used by both list views. Lives in `catalog` (not `config`) since the catalog-key-fallback logic (`catalog_models`/`catalog_datasets` vs IFAC `tools`/`datasets`) is catalog-domain knowledge.
- Modify: `pipes/catalog/utils.py` — add `get_curation_chips(catalog_item) -> list[dict]` (catalog name, catalog pk, status, status_label).
- Modify: `pipes/catalog/views/CatalogModelListView.py` — add `configs_in_flight` context var.
- Modify: `pipes/catalog/views/CatalogDatasetListView.py` — same, dataset-flavored.
- Modify: `pipes/catalog/templates/catalog-model-list.html` — add Configs in Flight table; add Public/Catalogs columns to Inventory table; change `curated_only` call.
- Modify: `pipes/catalog/templates/catalog-dataset-list.html` — same.
- Modify: `pipes/catalog/templates/catalog-left-sidebar.html` — remove "Sources → Configs" nav item.
- Modify: `pipes/config/urls.py` — remove the four `catalog_config_record_*` URL patterns.
- Modify: `pipes/config/views/ConfigRecordListView.py`, `ConfigRecordCreateView.py`, `ConfigRecordUpdateView.py`, `ConfigRecordDeleteView.py`, and their templates (`config-record-list.html`, `config-record-update.html`, `config-record-create.html`) — remove catalog-section branches now that `catalog_config_record_*` URLs are gone (myproject branches stay).
- Test: `pipes/catalog/tests/test_config_intake.py` — name-extraction helper.
- Test: `pipes/catalog/tests/test_catalog_curation_chips.py` — chip-aggregation helper.
- Test: `pipes/catalog/tests/test_catalog_model_list_view.py`, `test_catalog_dataset_list_view.py` — extend with Configs-in-Flight + non-curated-visibility cases.
- Test: `pipes/config/tests/test_config_list.py` — remove/adjust catalog-section-specific cases that no longer apply once the route is gone (myproject cases stay).

---

### Task 1: Model/dataset name extraction helper

**Files:**
- Create: `pipes/catalog/config_intake.py`
- Test: `pipes/catalog/tests/test_config_intake.py`

**Interfaces:**
- Consumes: `pipes.config.parser.parse_config_content(content: str, fmt: str) -> tuple[dict, list[str]]`; `pipes.config.models.ConfigRecord` (`.data`, `.format`, `.name` fields).
- Produces: `extract_model_names(record: ConfigRecord, kind: str) -> ExtractionResult` where `kind` is `'catalog_model'` or `'catalog_dataset'`, and `ExtractionResult` is a `dataclass(names: list[str], parse_failed: bool)`. `names` is always non-empty (falls back to `[record.name]` on any parse failure, missing/empty key, or malformed entries); `parse_failed` is `True` only when `parse_config_content` itself reported errors or raised — not for a merely-missing/empty key, which is a legitimate empty-draft state. Later tasks (Task 3/5) call this directly and use `.parse_failed` to decide whether to show an "Unable to parse" indicator.

- [ ] **Step 1: Write failing tests for the happy path and every fallback case**

```python
# pipes/catalog/tests/test_config_intake.py
from django.test import TestCase
from pipes.config.models import ConfigRecord
from pipes.catalog.config_intake import extract_model_names


class ExtractModelNamesTests(TestCase):
    def _record(self, data, fmt='JSON', name='fallback-name', family='default'):
        return ConfigRecord(name=name, data=data, format=fmt, family=family, is_catalog=True)

    def test_extracts_names_from_catalog_models_key(self):
        record = self._record('{"catalog_models": [{"name": "wind-2029"}, {"name": "solar-2030"}]}')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['wind-2029', 'solar-2030'])
        self.assertFalse(result.parse_failed)

    def test_prefers_display_name_over_name(self):
        record = self._record('{"catalog_models": [{"name": "wind-2029", "display_name": "Wind 2029"}]}')
        self.assertEqual(extract_model_names(record, 'catalog_model').names, ['Wind 2029'])

    def test_extracts_dataset_names_from_catalog_datasets_key(self):
        record = self._record('{"catalog_datasets": [{"name": "load-curve"}]}')
        self.assertEqual(extract_model_names(record, 'catalog_dataset').names, ['load-curve'])

    def test_falls_back_to_ifac_tools_key_for_models(self):
        record = self._record('{"tools": [{"name": "ifac-tool-1"}]}', family='ifac')
        self.assertEqual(extract_model_names(record, 'catalog_model').names, ['ifac-tool-1'])

    def test_falls_back_to_ifac_datasets_key_for_datasets(self):
        record = self._record('{"datasets": [{"name": "ifac-dataset-1"}]}', family='ifac')
        self.assertEqual(extract_model_names(record, 'catalog_dataset').names, ['ifac-dataset-1'])

    def test_unparseable_content_sets_parse_failed_and_falls_back_to_record_name(self):
        record = self._record('{not valid json', name='broken-draft')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['broken-draft'])
        self.assertTrue(result.parse_failed)

    def test_missing_key_is_not_a_parse_failure(self):
        record = self._record('{"something_else": []}', name='no-models-yet')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['no-models-yet'])
        self.assertFalse(result.parse_failed)

    def test_empty_list_is_not_a_parse_failure(self):
        record = self._record('{"catalog_models": []}', name='empty-list')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['empty-list'])
        self.assertFalse(result.parse_failed)

    def test_skips_entries_with_no_name_but_keeps_valid_ones(self):
        record = self._record('{"catalog_models": [{"display_name": ""}, {"name": "valid-one"}]}')
        self.assertEqual(extract_model_names(record, 'catalog_model').names, ['valid-one'])

    def test_falls_back_to_record_name_when_all_entries_nameless(self):
        record = self._record('{"catalog_models": [{"foo": "bar"}]}', name='all-nameless')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['all-nameless'])
        self.assertFalse(result.parse_failed)

    def test_falls_back_to_record_name_when_key_is_not_a_list(self):
        record = self._record('{"catalog_models": "oops-a-string"}', name='wrong-type')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['wrong-type'])
        self.assertFalse(result.parse_failed)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_config_intake --settings pipes.settings.local -v 2`
Expected: FAIL/ERROR — `ModuleNotFoundError: No module named 'pipes.catalog.config_intake'`

- [ ] **Step 3: Implement `extract_model_names(record, kind)` in `pipes/catalog/config_intake.py`**

```python
from dataclasses import dataclass

from pipes.config.parser import parse_config_content

_DEFAULT_KEYS = {'catalog_model': 'catalog_models', 'catalog_dataset': 'catalog_datasets'}
_IFAC_KEYS = {'catalog_model': 'tools', 'catalog_dataset': 'datasets'}


@dataclass
class ExtractionResult:
    names: list[str]
    parse_failed: bool


def extract_model_names(record, kind) -> ExtractionResult:
    """Best-effort extraction of model/dataset display names from a ConfigRecord's
    raw, unvalidated content. `names` is always non-empty, falling back to
    [record.name] on any parse failure or when no valid entries are found.
    `parse_failed` is True only when the content itself failed to parse —
    not for a legitimately empty/missing-key draft."""
```

Approach: call `parse_config_content(record.data or '', record.format)` inside a try/except (the parser returns `(data, errors)` rather than raising for the formats it knows, but guard broadly since `record.data` can be anything for a DRAFT). If an exception is caught or `errors` is non-empty, return `ExtractionResult([record.name], parse_failed=True)`. Otherwise try `_DEFAULT_KEYS[kind]` first, then `_IFAC_KEYS[kind]` as fallback, taking the first key present in `data` whose value is a `list`. For each dict entry in that list, take `entry.get('display_name') or entry.get('name')`, keep it only if it's a truthy string; collect into a list. If the resulting list is empty (key missing, not a list, or no entry yielded a name), return `ExtractionResult([record.name], parse_failed=False)` — this is a legitimate empty-draft state, not a parse failure. Otherwise return `ExtractionResult(names, parse_failed=False)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_config_intake --settings pipes.settings.local -v 2`
Expected: PASS (all 11 tests)

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/config_intake.py pipes/catalog/tests/test_config_intake.py
git commit -m "feat: add model/dataset name extraction helper for config intake"
```

---

### Task 2: Per-item curation-chip aggregation helper

**Files:**
- Modify: `pipes/catalog/utils.py`
- Test: `pipes/catalog/tests/test_catalog_curation_chips.py`

**Interfaces:**
- Consumes: `pipes.catalog.models.CatalogCurationItem` (`catalog`, `item`, `status` fields), `pipes.catalog.models.Catalog` (`name`, `pk`).
- Produces: `get_curation_chips(catalog_item: CatalogItem) -> list[dict]`, each dict `{'catalog_id': int, 'catalog_name': str, 'status': str, 'status_label': str}`, ordered by `catalog.name`. Used by Task 4 (template context).

- [ ] **Step 1: Write failing tests**

```python
# pipes/catalog/tests/test_catalog_curation_chips.py
from django.contrib.auth.models import User
from django.test import TestCase

from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogItem
from pipes.catalog.utils import get_curation_chips
from pipes.domain.models import Entity, EntityVersion


class GetCurationChipsTests(TestCase):
    def _make_item(self, name):
        entity = Entity.objects.create(family='default', kind='catalog_model', name=name)
        version = EntityVersion.objects.create(entity=entity, metadata={'name': name})
        return CatalogItem.objects.create(entity=entity, entity_version=version)

    def test_no_catalog_membership_returns_empty_list(self):
        item = self._make_item('m1')
        self.assertEqual(get_curation_chips(item), [])

    def test_single_catalog_returns_one_chip(self):
        item = self._make_item('m2')
        catalog = Catalog.objects.create(name='Grid Modernization')
        CatalogCurationItem.objects.create(catalog=catalog, item=item, status=CatalogCurationItem.Status.CURATED)
        chips = get_curation_chips(item)
        self.assertEqual(len(chips), 1)
        self.assertEqual(chips[0]['catalog_name'], 'Grid Modernization')
        self.assertEqual(chips[0]['status'], 'curated')
        self.assertEqual(chips[0]['status_label'], 'Curated')

    def test_multiple_catalogs_ordered_by_name(self):
        item = self._make_item('m3')
        cat_b = Catalog.objects.create(name='B Catalog')
        cat_a = Catalog.objects.create(name='A Catalog')
        CatalogCurationItem.objects.create(catalog=cat_b, item=item, status=CatalogCurationItem.Status.UNCURATED)
        CatalogCurationItem.objects.create(catalog=cat_a, item=item, status=CatalogCurationItem.Status.IN_CURATION)
        chips = get_curation_chips(item)
        self.assertEqual([c['catalog_name'] for c in chips], ['A Catalog', 'B Catalog'])
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_curation_chips --settings pipes.settings.local -v 2`
Expected: FAIL — `ImportError: cannot import name 'get_curation_chips'`

- [ ] **Step 3: Implement `get_curation_chips(catalog_item)` in `pipes/catalog/utils.py`**

```python
def get_curation_chips(catalog_item):
    """Return one dict per catalog this item belongs to, with that catalog's
    curation status, ordered by catalog name."""
    entries = (
        CatalogCurationItem.objects
        .filter(item=catalog_item)
        .select_related('catalog')
        .order_by('catalog__name')
    )
    return [
        {
            'catalog_id': e.catalog_id,
            'catalog_name': e.catalog.name,
            'status': e.status,
            'status_label': CatalogCurationItem.Status(e.status).label,
        }
        for e in entries
    ]
```

Add near the other catalog-item helpers in the file; `CatalogCurationItem` is already imported locally elsewhere in the module (follow the existing local-import pattern if it's not imported at module scope).

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_curation_chips --settings pipes.settings.local -v 2`
Expected: PASS (all 3 tests)

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/utils.py pipes/catalog/tests/test_catalog_curation_chips.py
git commit -m "feat: add per-item curation-chip aggregation helper"
```

---

### Task 3: Configs-in-Flight queryset + context in CatalogModelListView

**Files:**
- Modify: `pipes/catalog/views/CatalogModelListView.py`
- Test: `pipes/catalog/tests/test_catalog_model_list_view.py`

**Interfaces:**
- Consumes: `extract_model_names(record, 'catalog_model') -> ExtractionResult` (Task 1); `ConfigRecord` model fields (`is_catalog`, `context_kind`, `status`, `created_by`, `family`); `pipes.access.utils.user_has_role_on_object(user, obj, min_level)`.
- Produces: context var `configs_in_flight`, a list of dicts: `{'config': ConfigRecord, 'model_names': list[str], 'parse_failed': bool, 'can_edit': bool}`, ordered by `-created_at`. Consumed by Task 5 (template).

- [ ] **Step 1: Write failing tests**

```python
# add to pipes/catalog/tests/test_catalog_model_list_view.py
from django.contrib.contenttypes.models import ContentType
from pipes.access.models import AccessRole, UserResourceBinding
from pipes.config.models import ConfigRecord


class CatalogModelListConfigsInFlightTests(TestCase):
    def setUp(self):
        self.url = reverse('catalog_model_list')
        self.contributor_role = make_role('Contributor', 2)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='flight_user', password='pass')

    def _bind(self, user, record, role):
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.create(user=user, content_type=ct, object_id=record.pk, role=role)

    def test_draft_config_appears_in_configs_in_flight(self):
        record = ConfigRecord.objects.create(
            name='wind-draft', data='{"catalog_models": [{"name": "Wind 2030"}]}',
            format='JSON', family='default', is_catalog=True,
            context_kind='catalog_model', status=ConfigRecord.Status.DRAFT,
        )
        self._bind(self.user, record, self.contributor_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        flight = response.context['configs_in_flight']
        self.assertEqual(len(flight), 1)
        self.assertEqual(flight[0]['config'].pk, record.pk)
        self.assertEqual(flight[0]['model_names'], ['Wind 2030'])
        self.assertTrue(flight[0]['can_edit'])

    def test_submitted_config_does_not_appear(self):
        record = ConfigRecord.objects.create(
            name='wind-submitted', data='{}', format='JSON', family='default',
            is_catalog=True, context_kind='catalog_model', status=ConfigRecord.Status.SUBMITTED,
        )
        self._bind(self.user, record, self.contributor_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['configs_in_flight']), [])

    def test_dataset_context_kind_does_not_appear_on_model_page(self):
        record = ConfigRecord.objects.create(
            name='dataset-draft', data='{}', format='JSON', family='default',
            is_catalog=True, context_kind='catalog_dataset', status=ConfigRecord.Status.DRAFT,
        )
        self._bind(self.user, record, self.contributor_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['configs_in_flight']), [])

    def test_unbound_user_does_not_see_others_draft(self):
        other = User.objects.create_user(username='owner2', password='pass')
        record = ConfigRecord.objects.create(
            name='private-draft', data='{}', format='JSON', family='default',
            is_catalog=True, context_kind='catalog_model', status=ConfigRecord.Status.DRAFT,
        )
        self._bind(other, record, self.contributor_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['configs_in_flight']), [])

    def test_viewer_role_cannot_edit(self):
        record = ConfigRecord.objects.create(
            name='viewer-draft', data='{}', format='JSON', family='default',
            is_catalog=True, context_kind='catalog_model', status=ConfigRecord.Status.DRAFT,
        )
        self._bind(self.user, record, self.viewer_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertFalse(response.context['configs_in_flight'][0]['can_edit'])

    def test_unparseable_config_falls_back_to_record_name_without_erroring(self):
        record = ConfigRecord.objects.create(
            name='broken-draft', data='{not valid', format='JSON', family='default',
            is_catalog=True, context_kind='catalog_model', status=ConfigRecord.Status.DRAFT,
        )
        self._bind(self.user, record, self.contributor_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        flight = response.context['configs_in_flight'][0]
        self.assertEqual(flight['model_names'], ['broken-draft'])
        self.assertTrue(flight['parse_failed'])

    def test_empty_draft_is_not_flagged_as_parse_failure(self):
        record = ConfigRecord.objects.create(
            name='empty-draft', data='{}', format='JSON', family='default',
            is_catalog=True, context_kind='catalog_model', status=ConfigRecord.Status.DRAFT,
        )
        self._bind(self.user, record, self.contributor_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        flight = response.context['configs_in_flight'][0]
        self.assertEqual(flight['model_names'], ['empty-draft'])
        self.assertFalse(flight['parse_failed'])
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_model_list_view.CatalogModelListConfigsInFlightTests --settings pipes.settings.local -v 2`
Expected: FAIL — `KeyError: 'configs_in_flight'`

- [ ] **Step 3: Implement `configs_in_flight` context in `CatalogModelListView.get_context_data`**

Add to `pipes/catalog/views/CatalogModelListView.py`:

```python
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.catalog.config_intake import extract_model_names
from pipes.config.models import ConfigRecord
```

Add a module-level helper (shared shape with Task 6's dataset version — written independently here, deduplication is not required by the plan but the implementer may factor it out):

```python
def _configs_in_flight(user, context_kind):
    ct_config = ContentType.objects.get_for_model(ConfigRecord)
    base = ConfigRecord.objects.filter(
        is_catalog=True, context_kind=context_kind,
        status__in=[ConfigRecord.Status.DRAFT, ConfigRecord.Status.VALIDATED],
    )
    if not user.is_superuser:
        urb_ids = UserResourceBinding.objects.filter(
            user=user, content_type=ct_config,
        ).values_list('object_id', flat=True)
        user_group_ids = GroupMembership.objects.filter(user=user).values_list('group_id', flat=True)
        grb_ids = GroupResourceBinding.objects.filter(
            group_id__in=user_group_ids, content_type=ct_config,
        ).values_list('object_id', flat=True)
        base = base.filter(Q(pk__in=urb_ids) | Q(pk__in=grb_ids))
    records = base.distinct().order_by('-created_at')
    results = []
    for record in records:
        extraction = extract_model_names(record, context_kind)
        results.append({
            'config': record,
            'model_names': extraction.names,
            'parse_failed': extraction.parse_failed,
            'can_edit': user.is_superuser or user_has_role_on_object(user, record, min_level=2),
        })
    return results
```

In `get_context_data`, add: `context['configs_in_flight'] = _configs_in_flight(user, 'catalog_model')` (guard for anonymous users: `if user.is_authenticated else []`, since `UserResourceBinding.objects.filter(user=user, ...)` with an `AnonymousUser` should short-circuit to empty rather than error — test this path too if not already covered by existing anonymous-access tests).

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_model_list_view --settings pipes.settings.local -v 2`
Expected: PASS (all tests, old and new)

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/views/CatalogModelListView.py pipes/catalog/tests/test_catalog_model_list_view.py
git commit -m "feat: add configs-in-flight context to CatalogModelListView"
```

---

### Task 4: Inventory visibility change + curation chips in CatalogModelListView

**Files:**
- Modify: `pipes/catalog/views/CatalogModelListView.py`
- Test: `pipes/catalog/tests/test_catalog_model_list_view.py`

**Interfaces:**
- Consumes: `get_visible_catalog_items` (existing, `curated_only` param now passed `False`); `get_curation_chips` (Task 2).
- Produces: each `entry` in the existing `entries` context var gains `.curation_chips` (list, from Task 2) and uses `entry.entity_version.metadata` for `approved_public` display (already a model field, just needs template wiring in Task 5 — no new context var needed here beyond the chips attribute).

- [ ] **Step 1: Write failing tests**

```python
# add to pipes/catalog/tests/test_catalog_model_list_view.py
class CatalogModelListInventoryVisibilityTests(TestCase):
    def setUp(self):
        self.url = reverse('catalog_model_list')
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='inv_user', password='pass')

    def test_uncurated_item_visible_to_bound_user(self):
        entity, _, item = make_catalog_model('uncurated_m', user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=entity.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(item.pk, pks)

    def test_item_curation_chips_present_on_entry(self):
        entity, _, item = make_catalog_model('chip_m', user=self.user)
        catalog = Catalog.objects.create(name='Grid Mod')
        CatalogCurationItem.objects.create(catalog=catalog, item=item, status=CatalogCurationItem.Status.CURATED)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=entity.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        entry = next(e for e in response.context['entries'] if e.pk == item.pk)
        self.assertEqual(entry.curation_chips[0]['catalog_name'], 'Grid Mod')
```

Note: `make_catalog_model` and `Catalog`/`CatalogCurationItem`/`Entity` imports already exist in this test file per the research report's representative example — add imports only if missing.

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_model_list_view.CatalogModelListInventoryVisibilityTests --settings pipes.settings.local -v 2`
Expected: FAIL — uncurated item absent from `entries`; `AttributeError: 'CatalogItem' object has no attribute 'curation_chips'`

- [ ] **Step 3: Change `curated_only` and attach chips in `CatalogModelListView.get_context_data`**

Change:
```python
items = list(
    get_visible_catalog_items(
        user, 'catalog_model', curated_only=False,
        require_approved_public=not user.is_authenticated,
    )
    .select_related('entity_version')
)
```
(Removes the `curated_only=not is_admin` branch — `is_admin` context var stays if used elsewhere in the template, otherwise leave it, it's harmless.)

After building `entries` (after sort, before returning context), attach chips:
```python
from pipes.catalog.utils import get_curation_chips
for entry in entries:
    entry.curation_chips = get_curation_chips(entry)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_model_list_view --settings pipes.settings.local -v 2`
Expected: PASS (all tests)

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/views/CatalogModelListView.py pipes/catalog/tests/test_catalog_model_list_view.py
git commit -m "feat: show uncurated items and curation chips in model inventory"
```

---

### Task 5: Update catalog-model-list.html template

**Files:**
- Modify: `pipes/catalog/templates/catalog-model-list.html`

**Interfaces:**
- Consumes: `configs_in_flight` (Task 3), `entries[].curation_chips` (Task 4), `entries[].entity_version.entity.approved_public` → actually `CatalogItem.approved_public` is on the `CatalogItem` itself, i.e. `entry.approved_public` directly (entry *is* the `CatalogItem`).
- Produces: rendered page. No further tasks consume this directly (browser-verified in Task 9).

- [ ] **Step 1: No automated test for template rendering beyond view-level context assertions already in Task 3/4 — add one view-test asserting response content contains expected row markers**

```python
# add to pipes/catalog/tests/test_catalog_model_list_view.py
class CatalogModelListTemplateRenderTests(TestCase):
    def test_page_renders_configs_in_flight_and_inventory_sections(self):
        self.contributor_role = make_role('Contributor', 2)
        user = User.objects.create_user(username='render_user', password='pass')
        record = ConfigRecord.objects.create(
            name='render-draft', data='{"catalog_models": [{"name": "Render Model"}]}',
            format='JSON', family='default', is_catalog=True,
            context_kind='catalog_model', status=ConfigRecord.Status.DRAFT,
        )
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.create(user=user, content_type=ct, object_id=record.pk, role=self.contributor_role)
        self.client.force_login(user)
        response = self.client.get(reverse('catalog_model_list'))
        self.assertContains(response, 'Configs in Flight')
        self.assertContains(response, 'Render Model')
        self.assertContains(response, 'Inventory')

    def test_parse_failed_config_shows_unable_to_parse_indicator(self):
        self.contributor_role = make_role('Contributor', 2)
        user = User.objects.create_user(username='render_broken_user', password='pass')
        record = ConfigRecord.objects.create(
            name='broken-render', data='{not valid', format='JSON', family='default',
            is_catalog=True, context_kind='catalog_model', status=ConfigRecord.Status.DRAFT,
        )
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.create(user=user, content_type=ct, object_id=record.pk, role=self.contributor_role)
        self.client.force_login(user)
        response = self.client.get(reverse('catalog_model_list'))
        self.assertContains(response, 'Unable to parse')
```

- [ ] **Step 2: Run test to verify it fails**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_model_list_view.CatalogModelListTemplateRenderTests --settings pipes.settings.local -v 2`
Expected: FAIL — "Configs in Flight" / "Inventory" not found in response content

- [ ] **Step 3: Add the Configs in Flight table and Inventory column changes to `catalog-model-list.html`**

Insert before the existing `{% if entries %}` block (after the header/search/filter-bar markup, matching the mockup's agreed layout — rowspan grouping, Model Name first then Config, Status/Family/Created By/Created/Action spanning):

```html
<div class="section-head">
  <i class="fa-solid fa-file-pen"></i>
  <h2>Configs in Flight</h2>
</div>
<hr class="divider">
{% if configs_in_flight %}
<table class="table k-table">
  <thead>
    <tr><th>Model Name</th><th>Config</th><th>Status</th><th>Family</th><th>Created By</th><th>Created</th><th></th></tr>
  </thead>
  <tbody>
    {% for flight in configs_in_flight %}
      {% for model_name in flight.model_names %}
      <tr>
        <td>
          {{ model_name }}
          {% if flight.parse_failed %}<span class="badge-pill badge-draft" title="Could not parse this config's content">Unable to parse</span>{% endif %}
        </td>
        {% if forloop.first %}
        <td rowspan="{{ flight.model_names|length }}">
          <a href="{% url 'myproject_config_record_update' flight.config.pk %}">{{ flight.config.name }}</a>
        </td>
        <td rowspan="{{ flight.model_names|length }}">
          <span class="badge-pill">{{ flight.config.get_status_display }}</span>
        </td>
        <td rowspan="{{ flight.model_names|length }}">{{ flight.config.family }}</td>
        <td rowspan="{{ flight.model_names|length }}">{{ flight.config.created_by }}</td>
        <td rowspan="{{ flight.model_names|length }}" class="text-muted">{{ flight.config.created_at|date:"Y-m-d" }}</td>
        <td rowspan="{{ flight.model_names|length }}">
          {% if flight.can_edit %}<a href="{% url 'myproject_config_record_update' flight.config.pk %}">Edit / Submit →</a>{% endif %}
        </td>
        {% endif %}
      </tr>
      {% endfor %}
    {% endfor %}
  </tbody>
</table>
{% else %}
<p class="text-muted small">No draft or validated model configs.</p>
{% endif %}
```

Note on URL: `flight.config` is reached via `myproject_config_record_update` since `catalog_config_record_update` is being retired in Task 7 — confirm this task runs after Task 7, or temporarily point at `catalog_config_record_update` and fix in Task 7's cleanup pass (the plan sequences Task 7 after this one; add a one-line TODO-free fix-forward note instead: implementer should sequence Task 7 before finalizing this URL, or do both in the same sitting).

In the Inventory table (existing `{% for entry in entries %}` loop), add two `<th>`/`<td>` pairs — Public and Catalogs — using `entry.approved_public` and `entry.curation_chips`:

```html
<th>Public</th>
<th>Catalogs &amp; Curation Status</th>
```
```html
<td>
  {% if entry.approved_public %}<span class="badge-pill badge-public">Approved public</span>{% else %}—{% endif %}
</td>
<td>
  {% if entry.curation_chips %}
    {% for chip in entry.curation_chips %}
      <div class="catalog-chip">
        <a href="{% url 'catalog_detail' chip.catalog_id %}">{{ chip.catalog_name }}</a>
        <span class="badge-pill">{{ chip.status_label }}</span>
      </div>
    {% endfor %}
  {% else %}
    <span class="no-catalog">Not added to any catalog yet</span>
  {% endif %}
</td>
```
(Confirm `catalog_detail` is the correct existing URL name for a Catalog's detail page — if it differs, e.g. `catalog_detail_view`, use the actual name from `pipes/catalog/urls.py`.)

Add the badge/chip CSS classes (`.badge-pill`, `.badge-public`, `.catalog-chip`, `.no-catalog`, `.section-head`, `.divider`) to `pipes/catalog/static/css/catalog.css` if they don't already exist, matching the brainstorm mockup's styling.

- [ ] **Step 4: Run test to verify it passes**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_model_list_view --settings pipes.settings.local -v 2`
Expected: PASS (all tests)

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/templates/catalog-model-list.html pipes/catalog/static/css/catalog.css pipes/catalog/tests/test_catalog_model_list_view.py
git commit -m "feat: render configs-in-flight and inventory curation chips on model list page"
```

---

### Task 6: Mirror Tasks 3-5 for CatalogDatasetListView

**Files:**
- Modify: `pipes/catalog/views/CatalogDatasetListView.py`
- Modify: `pipes/catalog/templates/catalog-dataset-list.html`
- Test: `pipes/catalog/tests/test_catalog_dataset_list_view.py`

**Interfaces:**
- Consumes: `extract_model_names(record, 'catalog_dataset')` (Task 1), `get_curation_chips` (Task 2), `get_visible_catalog_items(..., curated_only=False)`.
- Produces: same shape as Tasks 3-5, dataset-flavored (`context_kind='catalog_dataset'`, metadata key `data_format` instead of `type`).

- [ ] **Step 1: Write failing tests** — port every test from Tasks 3, 4, and 5's test classes into `test_catalog_dataset_list_view.py`, substituting `catalog_dataset_list` URL, `context_kind='catalog_dataset'`, `catalog_datasets` key, and a `make_catalog_dataset` helper (confirm/add if it doesn't already mirror `make_catalog_model` in this test file). Include the `parse_failed`/"Unable to parse" cases from Task 3/5 (`test_unparseable_config_falls_back_to_record_name_without_erroring`, `test_empty_draft_is_not_flagged_as_parse_failure`, `test_parse_failed_config_shows_unable_to_parse_indicator`) — don't drop them when porting.

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_dataset_list_view --settings pipes.settings.local -v 2`
Expected: FAIL (same failure modes as Tasks 3/4/5, dataset-flavored)

- [ ] **Step 3: Apply the same changes from Tasks 3-5 to `CatalogDatasetListView.py` and `catalog-dataset-list.html`**

Same `_configs_in_flight(user, 'catalog_dataset')` helper, same `curated_only=False` change, same chip attachment, same template additions (Configs in Flight table, Public + Catalogs columns) — using the dataset view/template's existing variable names (`active_format`, `all_formats`, `data_format`) in place of the model equivalents.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_dataset_list_view --settings pipes.settings.local -v 2`
Expected: PASS (all tests)

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/views/CatalogDatasetListView.py pipes/catalog/templates/catalog-dataset-list.html pipes/catalog/tests/test_catalog_dataset_list_view.py
git commit -m "feat: mirror configs-in-flight and inventory curation chips on dataset list page"
```

---

### Task 7: Retire the catalog-section config record routes and nav link

**Files:**
- Modify: `pipes/config/urls.py`
- Modify: `pipes/config/views/ConfigRecordListView.py`, `ConfigRecordCreateView.py`, `ConfigRecordUpdateView.py`, `ConfigRecordDeleteView.py`
- Modify: `pipes/config/templates/config-record-list.html`, `config-record-update.html`, `config-record-create.html`
- Modify: `pipes/catalog/templates/catalog-left-sidebar.html`
- Modify: `pipes/catalog/templates/catalog-model-list.html`, `catalog-dataset-list.html` (fix the "+ New" button and the `myproject_config_record_update` links added in Tasks 5/6 — now the only valid target, confirm no leftover `catalog_config_record_*` references remain)
- Test: `pipes/config/tests/test_config_list.py`, `test_config_record_create_view.py`, `test_config_record_update_view.py` — remove catalog-section-specific test cases; keep/adjust myproject-section cases.

**Interfaces:**
- Consumes: nothing new.
- Produces: nothing consumed by later tasks — this is the cleanup task, verified by Task 8/9.

- [ ] **Step 1: Write a failing test asserting the old catalog routes are gone**

```python
# add to pipes/config/tests/test_config_list.py
from django.urls import reverse, NoReverseMatch

class CatalogConfigRoutesRetiredTests(TestCase):
    def test_catalog_config_record_list_url_no_longer_resolves(self):
        with self.assertRaises(NoReverseMatch):
            reverse('catalog_config_record_list')

    def test_catalog_config_record_create_url_no_longer_resolves(self):
        with self.assertRaises(NoReverseMatch):
            reverse('catalog_config_record_create')
```

- [ ] **Step 2: Run test to verify it fails**

Run: `docker compose exec app python manage.py test pipes.config.tests.test_config_list.CatalogConfigRoutesRetiredTests --settings pipes.settings.local -v 2`
Expected: FAIL — `reverse()` succeeds (routes still exist), so `assertRaises` fails.

- [ ] **Step 3: Remove the four `catalog_config_record_*` URL patterns from `pipes/config/urls.py`, then remove now-dead `section == 'catalog'` branches**

Delete these lines from `urlpatterns`:
```python
path('catalog/configs/', ConfigRecordListView.as_view(), name='catalog_config_record_list'),
path('catalog/configs/create/', ConfigRecordCreateView.as_view(), name='catalog_config_record_create'),
path('catalog/configs/<int:pk>/', ConfigRecordUpdateView.as_view(), name='catalog_config_record_update'),
path('catalog/configs/<int:pk>/delete/', ConfigRecordDeleteView.as_view(), name='catalog_config_record_delete'),
```

In `ConfigRecordListView.py`'s `_section_from_request`, `get_queryset`, and `get_context_data`: since `section` can now only be `'myproject'` or `''` (no more `'catalog'` from a resolvable URL), simplify by removing the `is_catalog`/`section == 'catalog'` branch — `get_queryset` should just filter `is_catalog=False` unconditionally for the (now sole) `myproject_config_record_list` route, and `_section_from_request`'s `catalog_` prefix check can be removed. Apply the equivalent simplification in `ConfigRecordCreateView.py` (section always `'myproject'`), `ConfigRecordUpdateView.py`, and `ConfigRecordDeleteView.py` (redirect target always `myproject_config_record_list`). In the three templates, remove the `{% if section == 'catalog' %}`/`{% else %}` branches, keeping only the myproject rendering path.

In `catalog-left-sidebar.html`, remove the "Sources → Configs" `<li>` block (the `<h5>Sources</h5>` heading too, if "Configs" was its only child — confirm by reading the full file before deleting the heading).

In `catalog-model-list.html`/`catalog-dataset-list.html`, change the "+ New" button's target from `catalog_config_record_create?kind=catalog_model` to `myproject_config_record_create?kind=catalog_model` (and `catalog_dataset` respectively), and confirm the `myproject_config_record_update` links added in Tasks 5/6 are correct (they were written anticipating this change).

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.config.tests pipes.catalog.tests --settings pipes.settings.local -v 2`
Expected: PASS (all tests across both apps — this is the widest-blast-radius task, run the full suite for both apps)

- [ ] **Step 5: Commit**

```bash
git add pipes/config/urls.py pipes/config/views pipes/config/templates pipes/catalog/templates pipes/config/tests
git commit -m "refactor: retire catalog-section config record routes, merge into inventory pages"
```

---

### Task 8: Documentation maintenance

**Files:**
- Modify: `docs/claude/02-project-modules.md`
- Modify: `docs/claude/04-adrs-table.md`
- Create: `docs/ADRs/0026-catalog-config-inventory-merge.md`

**Interfaces:**
- Consumes: nothing (documentation only).
- Produces: nothing (terminal task before Task 9's manual verification).

- [ ] **Step 1: Write the new ADR**

Create `docs/ADRs/0026-catalog-config-inventory-merge.md` documenting: the Configs-in-Flight/Inventory split on `catalog_model_list`/`catalog_dataset_list`; the Inventory visibility change (binding-based, not curation-gated — `curated_only=False`); retirement of `catalog_config_record_*` routes; the model-name-extraction fallback behavior. Follow the existing ADR format (see `docs/ADRs/0025-anonymous-public-catalog-access.md` for a recent example of structure/tone). State facts about the current system, not change history, per CLAUDE.md §5.

- [ ] **Step 2: Update `docs/claude/04-adrs-table.md`**

Add a row for ADR 0026. Also fix the stale note on ADR 0020's gist line if it currently implies `approved_public` lives on `CatalogCurationItem` — it lives on `CatalogItem` as of commit `e308c78`/migration `0009_move_approved_public_to_catalog_item.py` (ADR 0023 already documents this; 0020's one-line gist just needs its wording checked and corrected if it overstates `CatalogCurationItem`'s role).

- [ ] **Step 3: Update `docs/claude/02-project-modules.md`**

Update the `catalog` section's description of `CatalogModelListView`/`CatalogDatasetListView` to describe the new Configs-in-Flight + Inventory structure, the `curated_only=False` visibility change, and removal of the standalone catalog-section config list. Remove any reference to `catalog_config_record_list` as a separate page.

- [ ] **Step 4: Verify CLAUDE.md's project-structure tree needs no changes**

`config_intake.py` is a new file under `pipes/catalog/` — add it to the project-structure tree in the root `CLAUDE.md` if that tree lists individual files at that level of detail (check current tree depth for `pipes/catalog/` before deciding whether to add it).

- [ ] **Step 5: Commit**

```bash
git add docs/ADRs/0026-catalog-config-inventory-merge.md docs/claude/02-project-modules.md docs/claude/04-adrs-table.md CLAUDE.md
git commit -m "docs: add ADR 0026 for catalog config/inventory merge"
```

---

### Task 9: Manual verification in the running app

**Files:** none (manual/browser verification only).

**Interfaces:** none.

- [ ] **Step 1: Start the dev stack**

Run: `docker compose up -d` (if not already running)

- [ ] **Step 2: Log in and visit `/catalog/models/`**

Confirm: Configs in Flight section shows draft/validated model configs with correct model names, rowspan grouping, and Edit/Submit links only where the logged-in user is Contributor+; Inventory section shows uncurated and curated items with Public badge and per-catalog chips; "+ New Model" button goes to `myproject_config_record_create?kind=catalog_model` and completes the create→draft→validate→submit flow, after which the item disappears from Configs in Flight and appears in Inventory as uncurated.

- [ ] **Step 3: Repeat for `/catalog/datasets/`**

Same checks, dataset-flavored.

- [ ] **Step 4: Confirm `/catalog/configs/` and the sidebar "Configs" link are gone**

Visiting `/catalog/configs/` directly should 404; the catalog left sidebar should no longer show a "Sources → Configs" entry.

- [ ] **Step 5: Confirm `/myproject/configs/` still works unaffected**

Non-catalog config list continues to function as before.
