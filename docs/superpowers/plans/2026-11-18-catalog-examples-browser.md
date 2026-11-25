# Catalog Examples Browser Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a page, scoped to one `Catalog`, that lists every example dataset nested inside visible IFAC `catalog_model` items' `inputs`/`outputs` → `general_data_description` → `examples`, with search and filters — built on a reusable, schema-marker-driven mechanism so a future view over a different nested block (any family) doesn't require touching the generic machinery.

**Architecture:** A `json_schema_extra` marker on the one IFAC schema field that holds the collection (`GeneralDataDescription.examples`) is read by a new, family-agnostic walker (`schema_collections.py`) that recurses through a `CatalogItem`'s raw `EntityVersion.metadata` dict, guided purely by the schema class's own field declarations (never re-validating the stored data). Each family registers its own small extractor function — keyed by view name, on its validator class, resolved the same way `CATALOG_KIND_VALIDATORS` already is — that turns a matched collection item plus its ancestor chain into a display row. `CatalogExamplesView` calls the walker once per visible `catalog_model` item in the catalog and renders the flattened, filtered result.

**Tech Stack:** Django views/templates, Pydantic v2 schemas, Django TestCase.

**Spec:** `docs/superpowers/specs/2026-11-18-catalog-examples-browser-design.md`

## Global Constraints

- No new DB model, migration, or sync job — extraction happens live on each request (design "Approaches").
- The walker and the view must never hardcode IFAC field names (`general_data_description`, `examples`, `category`, `provider`, `private`, `NDA`) — all of that lives only in `pipes/family/contrib/ifac/collection_views.py`.
- Operate on the raw metadata `dict`, guided by the schema class's `model_fields` declarations — never re-validate stored metadata through Pydantic on read (same convention as `metadata_display.py`).
- The page is anonymous-reachable; anonymous visitors see only examples belonging to `curated`-and-`approved_public` models in public catalogs (same rule as `CatalogBrowseView`/`CatalogModelListView`). `private`/`NDA` describe the described dataset, not a metadata-visibility restriction — no extra gating beyond the model's own public-approval state.
- `require_binding_for_uncurated=True` on `get_visible_catalog_items` cannot be combined with `catalog=` — scope to the catalog by filtering the returned queryset afterward (`.filter(catalogs=catalog)`), exactly as `CatalogModelListView`'s existing Inventory section does catalog-agnostically.
- A row's Model column links to `CatalogModelDetailView` only when a per-row `detail_viewable` flag is true (mirrors `CatalogModelListView`'s existing Inventory-table guard) — this page must never produce a 404 by linking an item the viewer can't open.
- Direction (`input`/`output`) is derived purely from which top-level schema field (`inputs` vs `outputs`) an example's ancestor chain passed through — never a field read off the example or `general_data_description` itself.

## Review Focus

- An example with no `location` field at all → `location_type` must resolve to `"Not specified"`, not raise. (Task 4)
- An `Input`/`Output` entry whose `general_data_description` is `None` (only `misc` populated) → the walker must produce zero rows for that block, not raise `AttributeError`/`TypeError` on a `None` value. (Task 3)
- An example that explicitly sets `private: false` while its enclosing `general_data_description` says `private: true` → the example's `False` must win; the override-with-fallback rule is "if not `None`", not "if truthy". (Task 4)
- A `catalog_model` item belonging to a family with no registered `catalog_data_examples` extractor (e.g. `default`) must contribute zero rows and must not prevent other items' rows from rendering. (Task 5)
- An uncurated item that's RBAC-visible (via the Inventory-style binding rule) but not curator-reachable must render its Model attribution as plain text on this page, never a link. (Task 5)

---

## File Structure

- `pipes/family/contrib/ifac/schemas/catalog_tool.py` — modify: add `ExampleDatasetSchema`, change `GeneralDataDescription.examples`'s item type and add the collection-view marker.
- `pipes/family/helpers/schema_collections.py` — create: generic, family-agnostic `walk_collection_view`.
- `pipes/family/contrib/ifac/collection_views.py` — create: IFAC's `extract_catalog_data_example_row`, the only IFAC-specific code in the mechanism.
- `pipes/family/contrib/ifac/validators/IfacValidator.py` — modify: register the extractor in `COLLECTION_VIEW_EXTRACTORS`.
- `pipes/family/utils.py` — modify: add `get_collection_view_extractor`.
- `pipes/catalog/views/CatalogExamplesView.py` — create: the view.
- `pipes/catalog/views/__init__.py`, `pipes/catalog/urls.py` — modify: wire up the new view.
- `pipes/catalog/templates/catalog-examples.html` — create: the page template.
- `pipes/catalog/templates/catalog-detail.html`, `pipes/catalog/templates/catalog-browse.html` — modify: add the "Examples" entry-point button.
- `docs/ADRs/0028-catalog-examples-browser.md`, `docs/claude/04-adrs-table.md`, `docs/claude/02-project-modules.md` — new ADR + doc updates.

---

### Task 1: ADR 0028 and documentation updates

**Files:**
- Create: `docs/ADRs/0028-catalog-examples-browser.md`
- Modify: `docs/claude/04-adrs-table.md`
- Modify: `docs/claude/02-project-modules.md`

**Interfaces:**
- Produces: nothing code-facing; later tasks don't depend on this task's content, only on the fact that it lands first per CLAUDE.md §4/§6 ("document new decisions as ADRs before implementation begins").

- [ ] **Step 1: Write `docs/ADRs/0028-catalog-examples-browser.md`**

Follow the format of `docs/ADRs/0026-catalog-config-inventory-merge.md` (`# ADR 0028 — Catalog Examples Browser`, `**Date:** 2026-11-18`, `**Status:** Accepted`, `## Context`, `## Decision`, `## Consequences`). Cover, each as its own numbered `## Decision` subsection, drawn from the design doc's "Design" section 1–7:
1. The `json_schema_extra={"pipes_collection_view": "<view_name>"}` marker convention and why it names a view rather than declaring context fields (design §1/Approaches).
2. The generic walker (`schema_collections.py:walk_collection_view`) and its ancestor-frame contract.
3. The per-family extractor-registration pattern (`COLLECTION_VIEW_EXTRACTORS` on each family's validator class, resolved via `family/utils.py:get_collection_view_extractor`), and that this is the *only* place IFAC-specific field names appear.
4. `ExampleDatasetSchema` as a dedicated subclass (not adding fields to the shared `CatalogDatasetSchema`), and why.
5. `CatalogExamplesView`'s visibility rule (Inventory-style binding visibility, scoped post-hoc to one catalog) and the `detail_viewable` guard.
6. The anonymous-access rule and that `private`/`NDA` describe the dataset, not a metadata-access restriction.
7. Non-goals: no new model/migration, no example detail page, no pagination (first version).

- [ ] **Step 2: Add the ADR's row to `docs/claude/04-adrs-table.md`**

One row: `| 0028 | `docs/ADRs/0028-catalog-examples-browser.md` | Catalog Examples Browser — schema-marker-driven generic collection views, starting with IFAC example datasets |`.

- [ ] **Step 3: Update the catalog section of `docs/claude/02-project-modules.md`**

Add a short paragraph after the existing `catalog` app description (or as its own bullet) noting: `CatalogExamplesView` (`/catalogs/<pk>/examples/`, `catalog_examples`) lists example datasets nested in IFAC `catalog_model` items' `inputs`/`outputs` → `general_data_description` → `examples`, built on the generic `pipes/family/helpers/schema_collections.py` walker and per-family `COLLECTION_VIEW_EXTRACTORS`; reference ADR 0028.

- [ ] **Step 4: Commit**

```bash
git add docs/ADRs/0028-catalog-examples-browser.md docs/claude/04-adrs-table.md docs/claude/02-project-modules.md
git commit -m "docs: add ADR 0028 for the catalog examples browser"
```

---

### Task 2: IFAC schema — `ExampleDatasetSchema` and the collection-view marker

**Files:**
- Modify: `pipes/family/contrib/ifac/schemas/catalog_tool.py`
- Test: `pipes/family/tests/test_ifac_example_dataset_schema.py`

**Interfaces:**
- Produces: `ExampleDatasetSchema` (in `pipes/family/contrib/ifac/schemas/catalog_tool.py`), a subclass of `CatalogDatasetSchema` adding `category: str | None`, `provider: str | None`, `private: bool | None`, `NDA: bool | None` (all `default=None`). `GeneralDataDescription.examples: list[ExampleDatasetSchema] | None`, with `json_schema_extra={"pipes_collection_view": "catalog_data_examples"}`. Later tasks read `GeneralDataDescription.model_fields['examples'].json_schema_extra` and validate full payloads through `CatalogToolValidator` (`pipes/family/contrib/ifac/validators/CatalogToolValidator.py`, unchanged — `SCHEMA_CLASS = ToolSchema`).

- [ ] **Step 1: Write the failing tests**

```python
# pipes/family/tests/test_ifac_example_dataset_schema.py
from django.test import TestCase
from pipes.family.contrib.ifac.schemas.catalog_tool import GeneralDataDescription
from pipes.family.contrib.ifac.validators.CatalogToolValidator import CatalogToolValidator


def _valid_tool_payload(extra_input=None):
    """A minimal fully-valid ToolSchema payload — mirrors
    example-data/catalog-models/reeds_single_catalog_model_ifac.toml's
    required-field shape (ToolMaturity's bools, authors, requirements)."""
    payload = {
        'catalog_schema': 'ifac_catalog_model', 'schema_version': '1.0',
        'name': 'test_tool', 'display_name': 'Test Tool', 'type': 'Capacity Expansion',
        'description': ['desc'], 'use_cases': ['planning'], 'prime_organization': 'NLR',
        'authors': [{'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'organization': 'NLR'}],
        'maturity': {
            'software_license': False, 'publication_history': True,
            'external_validation_documented': True, 'application': True,
            'external_validation_via_usage': True, 'input_output_interoperability': True,
            'data_accessibility_public': True, 'data_accessibility_proprietary': False,
            'secure_for_sensitive_data_handling': True, 'secure_independent_usage': True,
            'usability_via_GUI': False, 'usability_via_CLI': True,
            'accessible_for_external_users': True, 'support_available': True,
            'workflow_integration_list': [],
        },
        'teams': [{'organization': 'NLR', 'role': 'developer', 'contact': 'a@b.com'}],
        'expected_scenarios': [{'name': 's1', 'description': 'd'}],
        'requirements': {
            'spatial': [{'name': 'Zonal', 'extent': 'CONUS', 'fidelity': 'balancing area'}],
            'temporal': [{'name': 'Annual', 'extent': '2026-2050', 'resolution': 'annual', 'years': [2026]}],
        },
    }
    if extra_input is not None:
        payload['inputs'] = [extra_input]
    return payload


class ExampleDatasetSchemaOverrideFieldsTest(TestCase):
    def test_example_override_fields_survive_validation(self):
        example = {
            'name': 'load_2024', 'version': '1.0', 'location': 'https://example.com/data.csv',
            'category': 'Load (example override)', 'provider': 'Awardee', 'private': True, 'NDA': True,
        }
        gdd = {
            'name': 'Load Forecast Data', 'description': 'desc', 'priority': 'Minimum Viable Dataset',
            'category': 'Load', 'provider': 'Utility', 'examples': [example],
        }
        v = CatalogToolValidator(_valid_tool_payload(extra_input={'general_data_description': gdd}))
        self.assertTrue(v.validate(), v.errors)
        ex = v.instance.inputs[0].general_data_description.examples[0]
        self.assertEqual(ex.category, 'Load (example override)')
        self.assertEqual(ex.provider, 'Awardee')
        self.assertTrue(ex.private)
        self.assertTrue(ex.NDA)

    def test_example_without_overrides_defaults_to_none(self):
        example = {'name': 'load_2024', 'version': '1.0', 'location': 'https://example.com/data.csv'}
        gdd = {
            'name': 'Load Forecast Data', 'description': 'desc', 'priority': 'Minimum Viable Dataset',
            'category': 'Load', 'provider': 'Utility', 'examples': [example],
        }
        v = CatalogToolValidator(_valid_tool_payload(extra_input={'general_data_description': gdd}))
        self.assertTrue(v.validate(), v.errors)
        ex = v.instance.inputs[0].general_data_description.examples[0]
        self.assertIsNone(ex.category)
        self.assertIsNone(ex.provider)
        self.assertIsNone(ex.private)
        self.assertIsNone(ex.NDA)


class ExamplesCollectionMarkerTest(TestCase):
    def test_examples_field_carries_the_collection_view_marker(self):
        field_info = GeneralDataDescription.model_fields['examples']
        self.assertEqual(field_info.json_schema_extra, {'pipes_collection_view': 'catalog_data_examples'})
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.family.tests.test_ifac_example_dataset_schema --settings pipes.settings.local`
Expected: FAIL (`ExampleDatasetSchema`/marker don't exist yet; `category`/`provider`/`private`/`NDA` aren't recognized fields, so `ex.category` etc. raise `AttributeError`, and `json_schema_extra` is `None`).

- [ ] **Step 3: Implement in `pipes/family/contrib/ifac/schemas/catalog_tool.py`**

Immediately before `class GeneralDataDescription(BaseModel):` (currently line 89), add:

```python
class ExampleDatasetSchema(CatalogDatasetSchema):
    category: str | None = Field(title="category", default=None,
        description="Category of this example, if it differs from the general data description's category.")
    provider: str | None = Field(title="provider", default=None,
        description="Provider of this example, if it differs from the general data description's provider.")
    private: bool | None = Field(title="private", default=None,
        description="Whether this example is private, if it differs from the general data description's value.")
    NDA: bool | None = Field(title="NDA", default=None,
        description="Whether this example requires an NDA, if it differs from the general data description's value.")
```

Change the existing `examples` field (currently lines 163–167) to:

```python
    examples: list[ExampleDatasetSchema] | None = Field(
        title="examples",
        default=None,
        description="An optional list of example datasets that have been used for this category of input data.",
        json_schema_extra={"pipes_collection_view": "catalog_data_examples"},
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.family.tests.test_ifac_example_dataset_schema --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/family/contrib/ifac/schemas/catalog_tool.py pipes/family/tests/test_ifac_example_dataset_schema.py
git commit -m "feat: add example-level dataset overrides and collection-view marker to IFAC schema"
```

---

### Task 3: Generic collection walker

**Files:**
- Create: `pipes/family/helpers/schema_collections.py`
- Test: `pipes/family/tests/test_schema_collections.py`

**Interfaces:**
- Consumes: `pipes/family/helpers/schema_introspection.py`'s `extract_base_model_classes`, `is_list_annotation`, `list_item_annotation`, `non_none_union_args` (all already defined, unchanged).
- Produces: `walk_collection_view(schema_class: type[BaseModel], meta: dict, view_name: str, build_row: Callable[[dict, list[dict]], dict | None]) -> list[dict]`. Each ancestor frame is `{'field_name': str, 'value': dict, 'schema_class': type[BaseModel]}`. `build_row` receives `(item: dict, ancestors: list[dict])` and returns a row `dict` to keep or `None` to skip. This is the only symbol Task 4/5 import from this module.

This task is deliberately tested with synthetic schemas, not IFAC's — nothing here may know about `examples`/`general_data_description`/IFAC.

- [ ] **Step 1: Write the failing tests**

```python
# pipes/family/tests/test_schema_collections.py
from django.test import TestCase
from pydantic import BaseModel, Field
from pipes.family.helpers.schema_collections import walk_collection_view


class Leaf(BaseModel):
    label: str
    flag: bool | None = None


class Middle(BaseModel):
    name: str
    leaves: list[Leaf] | None = Field(default=None, json_schema_extra={'pipes_collection_view': 'test_view'})
    other_leaves: list[Leaf] | None = None  # unmarked — never collected


class Branch(BaseModel):
    middle: Middle | None = None


class Root(BaseModel):
    branches: list[Branch] | None = None
    unrelated: dict | None = None


class WalkCollectionViewTest(TestCase):
    def test_collects_items_from_marked_field_at_depth(self):
        meta = {'branches': [{'middle': {'name': 'm1', 'leaves': [{'label': 'a'}, {'label': 'b'}]}}]}
        rows = walk_collection_view(Root, meta, 'test_view', lambda item, ancestors: item)
        self.assertEqual([r['label'] for r in rows], ['a', 'b'])

    def test_ancestors_carry_field_name_value_and_schema_class(self):
        meta = {'branches': [{'middle': {'name': 'm1', 'leaves': [{'label': 'a'}]}}]}
        captured = []
        walk_collection_view(Root, meta, 'test_view', lambda item, ancestors: captured.append(ancestors))
        ancestors = captured[0]
        field_names = [f['field_name'] for f in ancestors]
        self.assertEqual(field_names, ['branches', 'middle'])
        self.assertEqual(ancestors[-1]['schema_class'], Middle)
        self.assertEqual(ancestors[-1]['value']['name'], 'm1')

    def test_unmarked_list_field_is_not_collected(self):
        meta = {'branches': [{'middle': {'name': 'm1', 'other_leaves': [{'label': 'skip-me'}]}}]}
        rows = walk_collection_view(Root, meta, 'test_view', lambda item, ancestors: item)
        self.assertEqual(rows, [])

    def test_build_row_returning_none_is_dropped(self):
        meta = {'branches': [{'middle': {'name': 'm1', 'leaves': [{'label': 'a'}, {'label': 'b'}]}}]}
        rows = walk_collection_view(
            Root, meta, 'test_view',
            lambda item, ancestors: item if item['label'] == 'b' else None,
        )
        self.assertEqual([r['label'] for r in rows], ['b'])

    def test_missing_marked_field_produces_no_rows_without_error(self):
        meta = {'branches': [{'middle': {'name': 'm1'}}]}
        rows = walk_collection_view(Root, meta, 'test_view', lambda item, ancestors: item)
        self.assertEqual(rows, [])

    def test_none_valued_nested_model_is_skipped_without_error(self):
        """Review Focus: a nested-model field explicitly set to None must not
        raise — it simply contributes no rows."""
        meta = {'branches': [{'middle': None}, {'middle': {'name': 'm2', 'leaves': [{'label': 'c'}]}}]}
        rows = walk_collection_view(Root, meta, 'test_view', lambda item, ancestors: item)
        self.assertEqual([r['label'] for r in rows], ['c'])

    def test_recursion_continues_past_a_match_to_find_other_matches_elsewhere(self):
        meta = {
            'branches': [
                {'middle': {'name': 'm1', 'leaves': [{'label': 'a'}]}},
                {'middle': {'name': 'm2', 'leaves': [{'label': 'b'}]}},
            ],
        }
        rows = walk_collection_view(Root, meta, 'test_view', lambda item, ancestors: item)
        self.assertEqual([r['label'] for r in rows], ['a', 'b'])

    def test_empty_metadata_produces_no_rows(self):
        self.assertEqual(walk_collection_view(Root, {}, 'test_view', lambda i, a: i), [])
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.family.tests.test_schema_collections --settings pipes.settings.local`
Expected: FAIL (`ModuleNotFoundError: pipes.family.helpers.schema_collections`)

- [ ] **Step 3: Implement `walk_collection_view` in `pipes/family/helpers/schema_collections.py`**

```python
def walk_collection_view(schema_class, meta: dict, view_name: str, build_row) -> list:
    rows = []
    _walk(schema_class, meta, view_name, build_row, [], rows)
    return rows
```

Internal helper `_walk(schema_class, value, view_name, build_row, ancestors, rows)`: if `schema_class` is `None` or `value` isn't a `dict`, return. Otherwise iterate `schema_class.model_fields.items()`; for each field read `field_value = value.get(field_name)` and `extra = field_info.json_schema_extra`. If `isinstance(extra, dict) and extra.get('pipes_collection_view') == view_name` and `isinstance(field_value, list)`, call `build_row(item, ancestors)` for each `item in field_value` that `isinstance(item, dict)`, appending non-`None` results to `rows`. Then, regardless of the marker, resolve the nested `BaseModel` class(es) for this field via `extract_base_model_classes(field_info.annotation)` (reuse as-is — picking `next(iter(classes))` when more than one union member is a `BaseModel` is an accepted limitation, not exercised by any current schema) and recurse: for a list annotation (`list_item_annotation(field_info.annotation) is not None`), recurse into each dict item of `field_value` with a new frame `{'field_name': field_name, 'value': item, 'schema_class': nested_class}` appended to `ancestors`; for a non-list nested-model annotation, recurse into `field_value` itself (only if it `isinstance(field_value, dict)`) with the same kind of frame appended. A plain `dict`-typed field or a scalar is a leaf — no recursion.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.family.tests.test_schema_collections --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/family/helpers/schema_collections.py pipes/family/tests/test_schema_collections.py
git commit -m "feat: add generic schema-marker-driven collection walker"
```

---

### Task 4: IFAC extractor and per-family registry resolution

**Files:**
- Create: `pipes/family/contrib/ifac/collection_views.py`
- Modify: `pipes/family/contrib/ifac/validators/IfacValidator.py`
- Modify: `pipes/family/utils.py`
- Test: `pipes/family/tests/test_ifac_collection_views.py`

**Interfaces:**
- Consumes: `walk_collection_view` (Task 3, `pipes/family/helpers/schema_collections.py`); `get_validator_class` (existing, `pipes/family/utils.py`); `pipes.family.contrib.ifac.schemas.catalog_tool.ToolSchema` / `GeneralDataDescription`.
- Produces: `extract_catalog_data_example_row(example: dict, ancestors: list[dict]) -> dict`, exported from `pipes/family/contrib/ifac/collection_views.py`. `IfacValidator.COLLECTION_VIEW_EXTRACTORS = {'catalog_data_examples': extract_catalog_data_example_row}`. `pipes/family/utils.py:get_collection_view_extractor(family: str, view_name: str) -> Callable | None`. Task 5 calls `get_collection_view_extractor(item.entity.family, 'catalog_data_examples')` and, when not `None`, `walk_collection_view(schema_class, item.entity_version.metadata, 'catalog_data_examples', extractor)`.
- Row dict keys produced by `extract_catalog_data_example_row`: `name`, `display_name`, `description`, `version`, `data_format`, `resource_url`, `model_years`, `weather_years`, `units`, `scenarios`, `location_type`, `location_display`, `category`, `provider`, `private`, `NDA`, `data_description_name`, `direction` (`'input'`/`'output'`).

- [ ] **Step 1: Write the failing tests**

```python
# pipes/family/tests/test_ifac_collection_views.py
from django.test import TestCase
from pipes.family.models import Family
from pipes.family.helpers.schema_collections import walk_collection_view
from pipes.family.contrib.ifac.schemas.catalog_tool import ToolSchema
from pipes.family.contrib.ifac.collection_views import extract_catalog_data_example_row
from pipes.family.utils import get_collection_view_extractor

VIEW = 'catalog_data_examples'


def _meta(inputs=None, outputs=None):
    return {'inputs': inputs or [], 'outputs': outputs or []}


def _gdd(examples, **overrides):
    base = {'name': 'Load Forecast Data', 'description': 'd', 'priority': 'Minimum Viable Dataset',
            'category': 'Load', 'provider': 'Utility', 'private': True, 'NDA': False, 'examples': examples}
    base.update(overrides)
    return base


class ExtractCatalogDataExampleRowTest(TestCase):
    def _rows(self, meta):
        return walk_collection_view(ToolSchema, meta, VIEW, extract_catalog_data_example_row)

    def test_direction_is_positional_not_a_field_on_the_example(self):
        example = {'name': 'ex1', 'version': '1.0', 'location': 'https://x/y.csv'}
        meta = _meta(
            inputs=[{'general_data_description': _gdd([example])}],
            outputs=[{'general_data_description': _gdd([{**example, 'name': 'ex2'}])}],
        )
        rows = self._rows(meta)
        by_name = {r['name']: r['direction'] for r in rows}
        self.assertEqual(by_name, {'ex1': 'input', 'ex2': 'output'})

    def test_category_provider_fall_back_to_general_data_description(self):
        example = {'name': 'ex1', 'version': '1.0', 'location': 'https://x/y.csv'}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        row = self._rows(meta)[0]
        self.assertEqual(row['category'], 'Load')
        self.assertEqual(row['provider'], 'Utility')

    def test_example_own_category_provider_override_wins(self):
        example = {'name': 'ex1', 'version': '1.0', 'location': 'https://x/y.csv',
                   'category': 'Load (specific)', 'provider': 'Awardee'}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        row = self._rows(meta)[0]
        self.assertEqual(row['category'], 'Load (specific)')
        self.assertEqual(row['provider'], 'Awardee')

    def test_explicit_false_override_is_not_treated_as_unset(self):
        """Review Focus: the example's own False must win over the gdd's True —
        the rule is 'if not None', not 'if truthy'."""
        example = {'name': 'ex1', 'version': '1.0', 'location': 'https://x/y.csv', 'private': False}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])  # gdd.private = True
        row = self._rows(meta)[0]
        self.assertIs(row['private'], False)

    def test_location_type_from_structured_location(self):
        example = {'name': 'ex1', 'version': '1.0',
                   'location': {'system_type': 'S3', 'storage_path': 's3://bucket/key'}}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        self.assertEqual(self._rows(meta)[0]['location_type'], 'S3')

    def test_location_type_for_bare_string_location(self):
        example = {'name': 'ex1', 'version': '1.0', 'location': 'https://x/y.csv'}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        self.assertEqual(self._rows(meta)[0]['location_type'], 'Unstructured (string)')

    def test_location_type_when_missing(self):
        """Review Focus: a missing location must resolve to 'Not specified'."""
        example = {'name': 'ex1', 'version': '1.0'}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        self.assertEqual(self._rows(meta)[0]['location_type'], 'Not specified')

    def test_data_description_name_is_carried(self):
        example = {'name': 'ex1', 'version': '1.0', 'location': 'https://x/y.csv'}
        meta = _meta(inputs=[{'general_data_description': _gdd([example])}])
        self.assertEqual(self._rows(meta)[0]['data_description_name'], 'Load Forecast Data')


class GetCollectionViewExtractorTest(TestCase):
    def setUp(self):
        Family.objects.get_or_create(
            name='ifac', defaults={'display_name': 'IFAC', 'version': '0.1.0',
                                    'validator': 'pipes.family.contrib.ifac.validators.IfacValidator'},
        )
        Family.objects.get_or_create(
            name='default', defaults={'display_name': 'Default', 'version': '0.1.0',
                                       'validator': 'pipes.family.contrib.default.validators.DefaultValidator.DefaultValidator'},
        )

    def test_ifac_resolves_the_examples_extractor(self):
        self.assertIs(get_collection_view_extractor('ifac', VIEW), extract_catalog_data_example_row)

    def test_default_family_has_no_extractor_for_this_view(self):
        self.assertIsNone(get_collection_view_extractor('default', VIEW))

    def test_unknown_view_name_returns_none(self):
        self.assertIsNone(get_collection_view_extractor('ifac', 'not_a_real_view'))
```

Confirm the `default` family's validator import path in the second `get_or_create` against `pipes/family/registry.json` before running — use whatever dotted path that registry already uses for `default`, for consistency with production data.

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.family.tests.test_ifac_collection_views --settings pipes.settings.local`
Expected: FAIL (`ModuleNotFoundError: pipes.family.contrib.ifac.collection_views`; `get_collection_view_extractor` doesn't exist)

- [ ] **Step 3: Implement**

`pipes/family/utils.py` — add, alongside `get_catalog_schema_class`:

```python
def get_collection_view_extractor(family, view_name):
    try:
        validator_class = get_validator_class(family)
    except Family.DoesNotExist:
        return None
    extractors = getattr(validator_class, 'COLLECTION_VIEW_EXTRACTORS', {})
    return extractors.get(view_name)
```

`pipes/family/contrib/ifac/validators/IfacValidator.py` — add the import and class attribute:

```python
from pipes.family.contrib.ifac.collection_views import extract_catalog_data_example_row
# ...
class IfacValidator(DefaultValidator):
    CATALOG_KIND_VALIDATORS = {...}  # unchanged
    COLLECTION_VIEW_EXTRACTORS = {'catalog_data_examples': extract_catalog_data_example_row}
```

`pipes/family/contrib/ifac/collection_views.py` — new module:

```python
def extract_catalog_data_example_row(example: dict, ancestors: list) -> dict:
    gdd = next(f['value'] for f in reversed(ancestors) if f['schema_class'].__name__ == 'GeneralDataDescription')
    direction_frame = next(f for f in ancestors if f['field_name'] in ('inputs', 'outputs'))
    direction = 'input' if direction_frame['field_name'] == 'inputs' else 'output'

    location = example.get('location')
    if isinstance(location, dict):
        location_type = location.get('system_type') or 'Not specified'
        location_display = location.get('storage_path', '')
    elif isinstance(location, str) and location:
        location_type = 'Unstructured (string)'
        location_display = location
    else:
        location_type = 'Not specified'
        location_display = ''

    def _override(field):
        value = example.get(field)
        return value if value is not None else gdd.get(field)

    return {
        'name': example.get('name'), 'display_name': example.get('display_name'),
        'description': example.get('description'), 'version': example.get('version'),
        'data_format': example.get('data_format'), 'resource_url': example.get('resource_url'),
        'model_years': example.get('model_years', []), 'weather_years': example.get('weather_years', []),
        'units': example.get('units', []), 'scenarios': example.get('scenarios', []),
        'location_type': location_type, 'location_display': location_display,
        'category': _override('category'), 'provider': _override('provider'),
        'private': _override('private'), 'NDA': _override('NDA'),
        'data_description_name': gdd.get('name'), 'direction': direction,
    }
```

Match `f['schema_class'].__name__ == 'GeneralDataDescription'` (rather than importing `GeneralDataDescription` and comparing the class directly) only if it avoids a real circular import; otherwise prefer a direct class import/comparison — check `catalog_tool.py`'s own imports first, since `collection_views.py` already imports from it for `ToolSchema`/`GeneralDataDescription` in the test above and there's no reason the production module can't do the same.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.family.tests.test_ifac_collection_views --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/family/contrib/ifac/collection_views.py pipes/family/contrib/ifac/validators/IfacValidator.py pipes/family/utils.py pipes/family/tests/test_ifac_collection_views.py
git commit -m "feat: add IFAC examples extractor and per-family collection-view registry"
```

---

### Task 5: `CatalogExamplesView`

**Files:**
- Create: `pipes/catalog/views/CatalogExamplesView.py`
- Create: `pipes/catalog/templates/catalog-examples.html`
- Modify: `pipes/catalog/views/__init__.py`
- Modify: `pipes/catalog/urls.py`
- Test: `pipes/catalog/tests/test_catalog_examples_view.py`

**Interfaces:**
- Consumes: `get_visible_catalogs`, `get_visible_catalog_items`, `get_user_role_on_catalog_item` (`pipes/catalog/helpers/utils.py`); `CatalogCurationItem`, `CatalogGroup` (`pipes/catalog/models.py`); `get_catalog_schema_class`, `get_collection_view_extractor` (`pipes/family/utils.py`, Task 4); `walk_collection_view` (Task 3).
- Produces: `GET /catalogs/<pk>/examples/` named `catalog_examples`. Context keys: `catalog`, `is_public_view`, `rows` (list of row dicts, each row dict extended with `model_item`, `model_name`, `model_type`, `group_ids: set[int | str]` — `'ungrouped'` included where relevant — and `detail_viewable: bool`, on top of the keys Task 4 documents), `q`, `location_type_options`, `category_options`, `provider_options`, `model_type_options`, `group_options`, `selected_directions`, `selected_location_types`, `selected_categories`, `selected_providers`, `selected_model_types`, `selected_groups`, `selected_private` (`''`/`'yes'`/`'no'`), `selected_nda` (`''`/`'yes'`/`'no'`), `active_filters`, `active_filter_count`, `clear_filters_qs`, `total_count`, `filtered_count`.

- [ ] **Step 1: Write the failing tests**

```python
# pipes/catalog/tests/test_catalog_examples_view.py
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogItem
from pipes.domain.models import Entity, EntityVersion
from pipes.family.models import Family


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def _gdd(examples, **overrides):
    base = {'name': 'Load Forecast Data', 'description': 'd', 'priority': 'Minimum Viable Dataset',
            'category': 'Load', 'provider': 'Utility', 'private': False, 'NDA': False, 'examples': examples}
    base.update(overrides)
    return base


def make_ifac_tool(name, user=None, type_val='Capacity Expansion', inputs=None, outputs=None, family='ifac'):
    Family.objects.get_or_create(
        name='ifac', defaults={'display_name': 'IFAC', 'version': '0.1.0',
                                'validator': 'pipes.family.contrib.ifac.validators.IfacValidator'},
    )
    e = Entity.objects.create(family=family, kind='catalog_model', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'type': type_val, 'inputs': inputs or [], 'outputs': outputs or []},
    )
    item = CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user)
    return e, ev, item


def make_public_catalog(items, approve=True):
    cat = Catalog.objects.create(name='Public', is_public=True)
    cat.items.set(items)
    for item in items:
        CatalogCurationItem.objects.update_or_create(
            catalog=cat, item=item, defaults={'status': CatalogCurationItem.Status.CURATED},
        )
        if approve:
            CatalogItem.objects.filter(pk=item.pk).update(approved_public=True)
    return cat


class CatalogExamplesViewTest(TestCase):
    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_anonymous_sees_examples_from_approved_public_model_only(self):
        example = {'name': 'ex_pub', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, pub_item = make_ifac_tool('pub_tool', inputs=[{'general_data_description': _gdd([example])}])
        catalog = make_public_catalog([pub_item])

        example2 = {'name': 'ex_priv', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, unapproved_item = make_ifac_tool('unapproved_tool', inputs=[{'general_data_description': _gdd([example2])}])
        catalog.items.add(unapproved_item)
        CatalogCurationItem.objects.update_or_create(
            catalog=catalog, item=unapproved_item, defaults={'status': CatalogCurationItem.Status.CURATED},
        )  # curated but NOT approved_public

        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        names = [r['name'] for r in response.context['rows']]
        self.assertIn('ex_pub', names)
        self.assertNotIn('ex_priv', names)

    def test_bound_authenticated_user_sees_uncurated_examples(self):
        example = {'name': 'ex_uncurated', 'version': '1.0', 'location': 'https://x/y.csv'}
        entity, _, item = make_ifac_tool(
            'bound_tool', user=self.user, inputs=[{'general_data_description': _gdd([example])}],
        )
        catalog = Catalog.objects.create(name='Priv', is_public=False)
        catalog.items.add(item)  # auto-seeds UNCURATED CatalogCurationItem
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(user=self.user, content_type=ct, object_id=entity.pk, role=self.admin_role)

        self.client.force_login(self.user)
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        names = [r['name'] for r in response.context['rows']]
        self.assertIn('ex_uncurated', names)

    def test_unbound_authenticated_user_does_not_see_uncurated_examples_in_public_catalog(self):
        example = {'name': 'ex_hidden', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, item = make_ifac_tool('open_tool', inputs=[{'general_data_description': _gdd([example])}])
        catalog = Catalog.objects.create(name='Open', is_public=True)
        catalog.items.add(item)  # uncurated by default

        self.client.force_login(self.user)
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        names = [r['name'] for r in response.context['rows']]
        self.assertNotIn('ex_hidden', names)

    def test_item_not_in_this_catalog_contributes_no_rows(self):
        example = {'name': 'ex_other_catalog', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, item = make_ifac_tool('other_tool', inputs=[{'general_data_description': _gdd([example])}])
        make_public_catalog([item])  # visible, but in a DIFFERENT catalog
        empty_catalog = Catalog.objects.create(name='Empty', is_public=True)

        response = self.client.get(reverse('catalog_examples', args=[empty_catalog.pk]))
        self.assertEqual(response.context['rows'], [])

    def test_default_family_model_contributes_zero_rows_without_error(self):
        """Review Focus: a family with no registered extractor must not break the page."""
        e = Entity.objects.create(family='default', kind='catalog_model', name='default_tool')
        ev = EntityVersion.objects.create(
            entity=e, version=1, is_current=True,
            metadata={'name': 'default_tool', 'type': 'Capacity Expansion'},
        )
        item = CatalogItem.objects.create(entity=e, entity_version=ev)
        catalog = make_public_catalog([item])

        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['rows'], [])

    def test_direction_filter(self):
        in_ex = {'name': 'ex_in', 'version': '1.0', 'location': 'https://x/y.csv'}
        out_ex = {'name': 'ex_out', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, item = make_ifac_tool(
            't1', inputs=[{'general_data_description': _gdd([in_ex])}],
            outputs=[{'general_data_description': _gdd([out_ex])}],
        )
        catalog = make_public_catalog([item])

        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]) + '?direction=output')
        names = [r['name'] for r in response.context['rows']]
        self.assertEqual(names, ['ex_out'])

    def test_q_search_matches_example_name(self):
        ex1 = {'name': 'solar_profile', 'version': '1.0', 'location': 'https://x/y.csv'}
        ex2 = {'name': 'load_forecast', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, item = make_ifac_tool('t2', inputs=[{'general_data_description': _gdd([ex1, ex2])}])
        catalog = make_public_catalog([item])

        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]) + '?q=solar')
        names = [r['name'] for r in response.context['rows']]
        self.assertEqual(names, ['solar_profile'])

    def test_model_type_and_group_filters_and_options(self):
        ex = {'name': 'ex_grouped', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, item = make_ifac_tool(
            't3', type_val='Production Cost', inputs=[{'general_data_description': _gdd([ex])}],
        )
        catalog = make_public_catalog([item])
        group = CatalogGroup.objects.create(catalog=catalog, name='Cost Models')
        group.items.add(item)

        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertIn('Production Cost', response.context['model_type_options'])
        self.assertIn({'value': str(group.pk), 'label': 'Cost Models'}, response.context['group_options'])

        response = self.client.get(
            reverse('catalog_examples', args=[catalog.pk]) + f'?group={group.pk}',
        )
        self.assertEqual([r['name'] for r in response.context['rows']], ['ex_grouped'])

        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]) + '?group=ungrouped')
        self.assertEqual(response.context['rows'], [])

    def test_uncurated_but_bound_visible_row_is_not_detail_linked_for_non_curator(self):
        """Review Focus: Inventory-style visibility can surface an item a
        plain Contributor can see but not open — the row must not link."""
        example = {'name': 'ex_gated', 'version': '1.0', 'location': 'https://x/y.csv'}
        contributor_role = make_role('Contributor', 2)
        contributor = User.objects.create_user(username='contrib', password='pass')
        entity, _, item = make_ifac_tool(
            'gated_tool', user=contributor, inputs=[{'general_data_description': _gdd([example])}],
        )
        catalog = Catalog.objects.create(name='Gated', is_public=False)
        catalog.items.add(item)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=contributor, content_type=ct, object_id=entity.pk, role=contributor_role,
        )

        self.client.force_login(contributor)
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        row = next(r for r in response.context['rows'] if r['name'] == 'ex_gated')
        self.assertFalse(row['detail_viewable'])
        detail_url = reverse('mycatalog_model_detail', args=[item.pk])
        self.assertNotContains(response, f'href="{detail_url}"')

    def test_invisible_catalog_404s(self):
        catalog = Catalog.objects.create(name='Hidden', is_public=False)
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertEqual(response.status_code, 404)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_examples_view --settings pipes.settings.local`
Expected: FAIL (`NoReverseMatch: catalog_examples` — view/URL don't exist yet)

- [ ] **Step 3: Implement `CatalogExamplesView`, wiring, and template**

`pipes/catalog/views/CatalogExamplesView.py`:

```python
class CatalogExamplesView(View):
    def get(self, request, pk):
        catalog = get_object_or_404(get_visible_catalogs(request.user), pk=pk)
        is_public_view = not request.user.is_authenticated

        items = list(
            get_visible_catalog_items(
                request.user, 'catalog_model', curated_only=False,
                require_binding_for_uncurated=True, require_approved_public=is_public_view,
            )
            .filter(catalogs=catalog)
            .select_related('entity', 'entity_version')
        )

        grouped_item_ids = set()
        item_group_ids = {}  # item.pk -> set of group pk / 'ungrouped'
        for group in CatalogGroup.objects.filter(catalog=catalog).prefetch_related('items'):
            for gi in group.items.all():
                grouped_item_ids.add(gi.pk)
                item_group_ids.setdefault(gi.pk, set()).add(str(group.pk))
        for item in items:
            if item.pk not in grouped_item_ids:
                item_group_ids[item.pk] = {'ungrouped'}

        is_anonymous = is_public_view
        rows = []
        for item in items:
            schema_class = get_catalog_schema_class(item.entity.family, 'catalog_model')
            extractor = get_collection_view_extractor(item.entity.family, 'catalog_data_examples')
            if schema_class is None or extractor is None:
                continue
            is_curated_and_reachable = item.curation_entries.filter(
                catalog=catalog, status=CatalogCurationItem.Status.CURATED,
            ).exists() and (not is_anonymous or item.approved_public)
            if is_curated_and_reachable or request.user.is_superuser:
                detail_viewable = True
            else:
                role = get_user_role_on_catalog_item(request.user, item)
                detail_viewable = role is not None and role.level >= 4
            for row in walk_collection_view(
                schema_class, item.entity_version.metadata, 'catalog_data_examples', extractor,
            ):
                row.update({
                    'model_item': item,
                    'model_name': item.entity_version.metadata.get('name'),
                    'model_type': item.entity_version.metadata.get('type'),
                    'group_ids': item_group_ids.get(item.pk, set()),
                    'detail_viewable': detail_viewable,
                })
                rows.append(row)

        # facet option lists from the full unfiltered `rows` — see CatalogBrowseView
        # for the established pattern (sorted distinct non-empty values; group_options
        # built from CatalogGroup queryset + a synthetic 'ungrouped' entry only when
        # at least one row is ungrouped).
        # ... apply q + selected_* facets via request.GET.getlist, mirroring
        # CatalogBrowseView's querystring/active-filter-chip/clear-filters helpers.
        return render(request, 'catalog-examples.html', context)
```

Write the facet-option-computation and filtering blocks following `CatalogBrowseView`'s exact established shape (`all_items` pass to compute options, `_matches_q`/`_matches_facets`/`_matches` closures, `base_params`/`_qs`/`active_filters`/`clear_filters_qs`) — substitute this page's facets (`direction`, `location_type`, `category`, `provider`, `model_type`, `group`, `private`, `NDA`) for Browse's (`kind`, `type`, `group`). `private`/`NDA` are tri-state (`''`/`'yes'`/`'no'`, single-select, not `getlist`). Set `total_count`/`filtered_count` to the row counts before/after `q`+facets, matching `CatalogModelListView`'s naming.

`pipes/catalog/views/__init__.py` — add `from .CatalogExamplesView import CatalogExamplesView`.

`pipes/catalog/urls.py` — add, in the `# Web views` block near `catalog_browse`:
```python
path('catalogs/<int:pk>/examples/', CatalogExamplesView.as_view(), name='catalog_examples'),
```
and add `CatalogExamplesView` to the `from .views import (...)` list.

`pipes/catalog/templates/catalog-examples.html` — mirror `catalog-browse.html`'s skeleton (`extends`, `block title`, `block left_sidebar` gated on `is_public_view`, breadcrumb in `block sub_nav` ending in "Examples", search input + filters dropdown with one checkbox group per facet, active-filter chip row, `catalog-empty-state` blocks for "no rows at all" vs "no rows match filters"). The results table's columns: Example name, Category, Provider, Location (`location_type` badge + `location_display`), Private/NDA badges (render only when true, to keep "unset" and "explicitly false" visually identical — both show nothing), Direction badge, Model (`{% if row.detail_viewable %}<a href="...">{{ row.model_name }}</a>{% else %}{{ row.model_name }}{% endif %}`), Group badge(s) from `row.group_ids` cross-referenced against `group_options`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_examples_view --settings pipes.settings.local`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/views/CatalogExamplesView.py pipes/catalog/views/__init__.py pipes/catalog/urls.py pipes/catalog/templates/catalog-examples.html pipes/catalog/tests/test_catalog_examples_view.py
git commit -m "feat: add CatalogExamplesView listing IFAC example datasets per catalog"
```

---

### Task 6: Entry-point links from Manage and Browse

**Files:**
- Modify: `pipes/catalog/templates/catalog-detail.html`
- Modify: `pipes/catalog/templates/catalog-browse.html`
- Test: `pipes/catalog/tests/test_catalog_examples_view.py` (extend)

**Interfaces:**
- Consumes: `catalog_examples` URL name (Task 5).
- Produces: nothing new for later tasks — this is the last task.

- [ ] **Step 1: Write the failing tests**

Append to `pipes/catalog/tests/test_catalog_examples_view.py`:

```python
class CatalogExamplesEntryPointTests(TestCase):
    def test_examples_link_on_manage_page(self):
        admin_role = make_role('Admin', 5)
        admin = User.objects.create_user(username='manage_admin', password='pass')
        catalog = Catalog.objects.create(name='Linked', is_public=False)
        ct = ContentType.objects.get_for_model(Catalog)
        UserResourceBinding.objects.create(user=admin, content_type=ct, object_id=catalog.pk, role=admin_role)
        self.client.force_login(admin)
        response = self.client.get(reverse('catalog_detail', args=[catalog.pk]))
        self.assertContains(response, reverse('catalog_examples', args=[catalog.pk]))

    def test_examples_link_on_public_browse_page_for_anonymous(self):
        catalog = Catalog.objects.create(name='Browseable', is_public=True)
        response = self.client.get(reverse('catalog_browse', args=[catalog.pk]))
        self.assertContains(response, reverse('catalog_examples', args=[catalog.pk]))
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_examples_view.CatalogExamplesEntryPointTests --settings pipes.settings.local`
Expected: FAIL (link not present in either template yet)

- [ ] **Step 3: Implement**

In `pipes/catalog/templates/catalog-detail.html`, next to the existing "Browse" button (around the toolbar block that currently has `<a href="{% url 'catalog_browse' catalog.pk %}" ...>Browse</a>`), add:
```html
<a href="{% url 'catalog_examples' catalog.pk %}" class="btn btn-sm text-nowrap" style="background-color:#0079C2;color:#fff;font-size:0.82rem;">
  <i class="fa-solid fa-table-list me-1 fa-sm"></i>Examples
</a>
```

In `pipes/catalog/templates/catalog-browse.html`, next to the existing "Manage"/"Curate" button (the `{% if is_admin %}...{% elif is_curator %}...{% endif %}` block after the view-mode toggle), add the same button, shown unconditionally (not gated on `is_admin`/`is_curator`, since this page is anonymous-reachable):
```html
<a href="{% url 'catalog_examples' catalog.pk %}" class="btn btn-sm" style="background-color:#0079C2;color:#fff;">
  <i class="fa-solid fa-table-list me-1 fa-sm"></i>Examples
</a>
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_examples_view --settings pipes.settings.local`
Expected: PASS (whole file, including Task 5's tests)

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/templates/catalog-detail.html pipes/catalog/templates/catalog-browse.html pipes/catalog/tests/test_catalog_examples_view.py
git commit -m "feat: link the catalog examples page from Manage and Browse"
```
