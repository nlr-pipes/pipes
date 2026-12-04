# ADR 0028 — Catalog Examples Browser

**Date:** 2026-11-18
**Updated:** 2026-11-18, 2026-11-22, 2026-12-03
**Status:** Accepted

---

## Context

Within one catalog, GSC `catalog_model` entries (tools) each declare `inputs`/`outputs`,
each of which may carry a `general_data_description` block, which may in turn list
`examples` — real example datasets that have actually been used for that input/output.
This data is visible only by opening one model's detail page at a time and reading
through its metadata tree; there is no way to see, across every model in a catalog, what
example datasets already exist and which tool already uses them.

The primary use case is a user scoping out a new tool (or extending an existing one) who
wants to find datasets that other tools in the catalog already use for a similar
input/output, so they can reuse rather than recreate them. Model/direction attribution of
each example is itself a useful signal for this use case, not merely a filter.

The mechanism needed to answer this also needs to be reusable: a future page that flattens
some other repeated block nested in a catalog schema (GSC or any other family) should be
buildable the same way, triggered by markers on the Pydantic schema rather than new
hardcoded field-name logic per view.

---

## Decision

### 1. `json_schema_extra={"pipes_collection_view": "<view_name>"}` marker convention

A list field that should be flattened into a browsable collection view is marked with a
`json_schema_extra` key, `pipes_collection_view`, naming the view it feeds — e.g.
`GeneralDataDescription.examples` carries
`json_schema_extra={"pipes_collection_view": "catalog_data_examples"}`. The same key also
works at the whole-schema level, via `model_config = ConfigDict(json_schema_extra={...})`:
a schema class marked this way says "a record validated by me is, as a whole, one item of
that view," the class-level counterpart to a field marking one of its own lists (§8). The
marker names
*which view* a list feeds, not what context that view needs from its surroundings: the
context-assembly logic (which ancestor block holds the enclosing data, which top-level
block the item descends from, override-with-fallback rules between an item and its
parent) does not fit a declarative "context path" scheme, since different collection
views will need different, sometimes non-trivial per-item logic to assemble their rows.
Naming a view and letting a small per-family function build the row keeps the schema
annotation itself minimal and keeps all of that assembly logic in one obvious place
rather than spread across marker syntax.

### 2. Generic collection walker (`pipes/family/helpers/schema_collections.py`)

`walk_collection_view(schema_class, meta, view_name, build_row)` recursively walks a raw
metadata dict guided by `schema_class`'s own field declarations — never by the shape of
the dict's runtime values alone — looking for list fields whose
`Field(json_schema_extra={"pipes_collection_view": view_name})` matches `view_name`. Before
it starts walking, it also checks whether the root `schema_class` itself carries that same
marker in its own `model_config`, and if so, `build_row`s the entire `meta` dict as one
item (§8) — checked only at the root, never while recursing into nested fields, so a
schema that inherits the marker from a class-marked parent (an "item" subclass extending a
"standalone record" class, say) is never double-counted when it shows up nested inside
something else's list. It
reuses the existing schema-introspection primitives (`extract_base_model_classes`,
`is_list_annotation`, `list_item_annotation`, `non_none_union_args`) that already back
`metadata_display.py`/`metadata_form.py`, so it operates on the same "raw dict shaped by
the schema's type annotations" convention rather than re-validating stored metadata
through Pydantic on every read — a stored item that is slightly stale relative to the
current schema is still walked rather than raising.

For every item in a matching list, the walker calls `build_row(item, ancestors)` and
collects the non-`None` results. `ancestors` is the chain of enclosing frames from the
schema root down to (but not including) the matching list field, each a
`{'field_name', 'value', 'schema_class'}` dict, so `build_row` can read sibling/ancestor
context — e.g. the enclosing block's own fields, or which top-level field the chain
passed through — without the walker itself knowing anything about what that context
means. Recursion into nested models happens unconditionally, regardless of any marker on
the field being recursed into: a marker says "collect items from this particular list,"
never "stop looking elsewhere," so a schema can carry markers at multiple nesting depths
and the walker still finds all of them in one pass.

### 3. Per-family extractor registration (`COLLECTION_VIEW_EXTRACTORS`)

Each family's validator class may declare an optional `COLLECTION_VIEW_EXTRACTORS: dict[str,
Callable]` attribute, mapping a view name to the row-building function for that view —
the same per-family dispatch pattern `CATALOG_KIND_VALIDATORS` already uses for
`get_catalog_schema_class`. `pipes/family/utils.py:get_collection_view_extractor(family,
view_name)` resolves a family's validator class via `get_validator_class(family)` and
reads `getattr(validator_class, 'COLLECTION_VIEW_EXTRACTORS', {})`, so a family that
declares no collection views (the default family, which has no
`general_data_description`/`examples` concept) simply contributes an empty mapping rather
than requiring a guard at every call site.

`GscValidator.COLLECTION_VIEW_EXTRACTORS` registers
`{'catalog_data_examples': extract_catalog_data_example_row}`, with the function itself
defined alongside the GSC family's own code
(`pipes/family/contrib/gsc/collection_views.py`). This function — reading the
`general_data_description`/`examples`/`category` field names, and the positional
`inputs`/`outputs` distinction, directly — is the *only* place in the entire mechanism
where GSC-specific field names appear. Neither `schema_collections.py` nor the catalog
view built on it ever hardcodes an GSC field name; adding a second collection view (GSC
or any other family) means marking a field, writing one extractor function shaped like
this one, registering it in that family's `COLLECTION_VIEW_EXTRACTORS`, and writing a
thin view — the generic walker and the dispatch pattern do not change.

### 4. `ExampleDatasetSchema` is a dedicated subclass, not an extension of `CatalogDatasetSchema`

`CatalogDatasetSchema` (`pipes/family/contrib/gsc/schemas/catalog_dataset.py`) serves as
both the standalone `catalog_dataset` entity schema and the item type of
`GeneralDataDescription.examples`. The four per-example override fields
(`category`/`provider`/`private`/`NDA`, each optional, falling back to the enclosing
`general_data_description`'s own value when unset) only make sense in the nested
"example" context — a standalone catalog dataset has no enclosing block to override, so
there is nothing for those fields to fall back from. They therefore live on a new
subclass, `ExampleDatasetSchema(CatalogDatasetSchema)`, used only as the item type of
`examples`, rather than being added to the shared base class and left meaningless on
every standalone dataset. `ExampleDatasetSchema` is a strict superset of
`CatalogDatasetSchema` (adds optional fields only), so its use as `examples`' item type
is backward compatible with every already-submitted example.

### 5. `CatalogExamplesView` visibility: live copies in this catalog

`CatalogExamplesView` (`GET /catalogs/<pk>/datasets/`, `catalog_examples`) resolves its
catalog via `get_visible_catalogs(request.user)` — the same gate `CatalogBrowseView`
uses — and 404s if the catalog isn't visible. It walks the `catalog_model` copies returned by
`live_items(user, 'catalog_model', catalog=catalog)`
(`pipes/catalog/helpers/visibility.py`, ADR 0029 §8, §10): this catalog's own non-archived
copies that have a live version, and for an anonymous viewer only `approved_public` copies in a
public catalog. Only `live_metadata` is walked, so pending content, archived rows and
status-only rows never contribute examples, and an item that is curated only in another catalog
never appears on this page.

Each row carries `detail_viewable`, which is always `True` here: every row comes from a live copy
the viewer can already open, so the Model column always links to the item page
(`mycatalog_model_detail`).

### 6. Anonymous access: `private`/`NDA` describe the dataset, not a metadata-access restriction

`CatalogExamplesView` is anonymous-reachable, the same as `CatalogBrowseView`. For an anonymous
visitor, `live_items` restricts the underlying model set to `approved_public` live copies in this
public catalog. Beyond that single gate there is no extra restriction tied to an individual
example's `private`/`NDA` flags: those fields describe whether the *described dataset itself* is
private or requires an NDA to obtain, not whether its metadata is restricted from view. If the
owning model copy is approved for public viewing, all of its examples — private or NDA-flagged
ones included — are fully visible and searchable to everyone.

### 7. Non-goals

This feature adds no new DB model or migration — examples are extracted live from
`CatalogItem.live_metadata` on each request, the same in-Python, request-time approach
`CatalogModelListView`/`CatalogBrowseView` already use for filtering; a precomputed index
table would scale better but introduces sync-staleness risk not justified at today's
catalog sizes. There is no example detail page — an example is nested metadata on a
model, not a first-class entity, so a row links back to the owning model's item page, and
editing goes through the master edit page and the curation workflow (ADR 0029). There is no pagination in this first version,
consistent with the existing `CatalogModelListView`/`CatalogBrowseView` pages, which also
do not paginate; this is revisited only if performance proves this to be a problem in
practice.

### 8. Standalone `catalog_dataset` items join the same view, via a class-level marker

A catalog's own standalone `catalog_dataset` items — not nested inside any tool's
`inputs`/`outputs` — appear in Examples too, one row each, because GSC's
`CatalogDatasetSchema` (`pipes/family/contrib/gsc/schemas/catalog_dataset.py`) is exactly
the class `ExampleDatasetSchema` extends (ADR 0028 §4): a standalone dataset's own
metadata already has every field an "example" needs. `CatalogDatasetSchema.model_config`
carries `json_schema_extra={"pipes_collection_view": "catalog_data_examples"}`, so
`walk_collection_view(CatalogDatasetSchema, item.live_metadata, "catalog_data_examples",
extract_catalog_data_example_row)` — the exact same call shape `CatalogExamplesView`
already made for `catalog_model` items — produces one row per standalone dataset, with no
new per-kind code in the walker or the view beyond iterating a second `live_items(user,
'catalog_dataset', catalog=catalog)` call alongside the existing `catalog_model` one.

`extract_catalog_data_example_row` (`pipes/family/contrib/gsc/collection_views.py`)
branches on whether it found an enclosing `GeneralDataDescription` in `ancestors`: when it
didn't — always true for this root-level call, since a root call's `ancestors` is `[]` —
the row is a standalone dataset, not a nested example. `direction` becomes the literal
string `'dataset'` (a third value alongside `'input'`/`'output'`), and every field that
would otherwise fall back to the enclosing `general_data_description` (`category`,
`provider`, `private`, `NDA`) reads straight off the dataset's own metadata instead, which
simply doesn't have those four fields — they resolve to `None`, same as an unset override
on a nested example. The Examples page's "Direction" filter gains a third checkbox,
"Datasets", and its badge a third color; the table's "Model" column is renamed "Source"
and links through `row.detail_url_name` (`mycatalog_model_detail` or
`mycatalog_dataset_detail`, keyed off `item.entity.kind`) rather than a `catalog_model`-only
hardcoded URL name.

Visibility, search and every other facet are unaffected: a dataset row is subject to the
exact same `live_items(user, 'catalog_dataset', catalog=catalog)` visibility rule §5
already established for models, and flows through the same group/category/provider/
private/NDA filtering and `q` search as any other row, because it is, by this point, just
another row in the same list.

---

## Consequences

- A second collection view, for a different nested block in GSC or another family,
  requires only: a `pipes_collection_view` marker on the relevant schema field, one
  extractor function shaped like `extract_catalog_data_example_row`, an entry in that
  family's `COLLECTION_VIEW_EXTRACTORS`, and a thin view calling `walk_collection_view`
  with that view name — `schema_collections.py`, `family/utils.py`, and the catalog view
  pattern established here do not need to change.
- `pipes/family/helpers/schema_collections.py` is a new module, alongside
  `schema_introspection.py`/`metadata_form.py`/`metadata_display.py`, reusing the same
  introspection primitives rather than duplicating them.
- `pipes/family/contrib/gsc/collection_views.py` is a new module holding the one
  GSC-specific extractor function; it is the only place in the mechanism where
  `general_data_description`/`examples`/`category`/`provider`/`private`/`NDA`/
  `inputs`/`outputs` field names appear in code driving this feature.
- The item type of `GeneralDataDescription.examples` is `ExampleDatasetSchema`, a strict
  superset of `CatalogDatasetSchema`; this is additive and backward compatible with
  already-submitted metadata.
- The default family's catalogs show an empty Examples page, since `DefaultValidator`
  declares no `COLLECTION_VIEW_EXTRACTORS` entry for `catalog_data_examples` — no
  special-casing of "GSC only" is needed anywhere in `CatalogExamplesView` itself.
- Visibility for this page reuses, rather than introduces, RBAC semantics: the
  `live_items`/`get_visible_catalogs` helpers govern who sees which rows (ADR 0025, ADR 0029 §8).
- A top-level entity kind joining an existing collection view (§8) requires only: a
  `model_config` marker on its own schema class, a branch in the relevant extractor for
  "no enclosing context found," and one more `live_items(user, <kind>, catalog=catalog)`
  call in the view — `schema_collections.py`'s walker does not change, and no new view or
  URL is introduced. The one rule a future reuse must respect: the class-level marker is
  read only at a walk's root, so a schema that both carries the marker itself and is
  subclassed by some other field's item type (as `CatalogDatasetSchema` is, by
  `ExampleDatasetSchema`) never double-counts the subclass's nested instances.
