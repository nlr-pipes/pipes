# Catalog Examples Browser — Design

## Intent & why

Within one catalog, IFAC `catalog_model` entries (tools) each declare `inputs`/`outputs`,
each of which may carry a `general_data_description` block, which may in turn list
`examples` — real example datasets that have actually been used for that input/output.
Today that data is only visible by opening one model's detail page at a time and reading
through its metadata tree. There's no way to see, across every model in a catalog, what
example datasets already exist and who's already using them.

The primary use case: a user scoping out a new tool (or extending an existing one) wants
to find datasets that other tools in the catalog already use for a similar input/output,
so they can reuse rather than recreate them. The page needs to answer "what data like
this already exists in this catalog, and which tool uses it" — so model/direction
attribution is itself a useful signal, not just a filter.

The user also wants the underlying mechanism to be reusable: future pages that flatten
some other repeated block nested in a catalog schema (IFAC or any other family) should be
buildable the same way, triggered by markers on the Pydantic schema rather than new
hardcoded field-name logic per view.

## Goals

- A new page, scoped to one `Catalog`, listing every example dataset nested under visible
  IFAC `catalog_model` items' `inputs`/`outputs` → `general_data_description` → `examples`.
- General text search, plus filters: direction (input/output), location type, category,
  provider, private, NDA (example-level), and model type + catalog group
  (model/catalog-level).
- Each row attributes its example to the owning model and whether it's an input or output.
- Anonymous visitors get the same page, narrowed to examples belonging to
  curated-and-published (`approved_public`) models in public catalogs — matching
  `CatalogBrowseView`'s existing anonymous rule. `private`/`NDA` describe the described
  dataset itself (whether *it* is private/needs an NDA), not a restriction on who can see
  the metadata about it — a publicly-approved model's examples are fully visible and
  searchable regardless of those flags.
- A reusable, family-agnostic mechanism — driven by `json_schema_extra` markers on the
  schema plus one small per-family extractor function — so a second view over a different
  nested block (in IFAC or another family) doesn't require touching the generic machinery.

## Non-goals

- No changes to the default family — it has no `general_data_description`/`examples`
  concept; this view will simply show nothing for default-family catalogs.
- No new DB model or sync job to index examples. Runtime extraction only (see Approaches).
- No example detail page — an example isn't a first-class entity, just nested metadata on
  a model; rows link back to the owning model's existing detail page.
- No editing from this view — examples continue to be edited via the existing
  schema-driven `CatalogItemEditView` form on the owning model.
- No cross-catalog view — explicitly scoped to one catalog, per the request.
- No pagination in this first version — existing catalog list pages (`CatalogModelListView`,
  `CatalogBrowseView`) don't paginate either; revisit only if this proves too slow in
  practice.

## Anti-goals

- The generic walker and the view itself must never hardcode IFAC field names
  (`general_data_description`, `examples`, `category`, ...). Everything IFAC-specific
  lives in one small extractor function, registered by the IFAC family itself — adding a
  second view for a different block should mean "add a marker, write one extractor,
  register it, write a thin view" and nothing else.

## Constraints

- Must follow existing RBAC/visibility rules for catalog items (`get_visible_catalog_items`,
  curated/uncurated/public-approval semantics from ADR 0025/0026) — this is a read surface
  over existing items, not a new resource type.
- Must follow the existing "operate on the raw metadata dict, guided by the schema class's
  field declarations" convention used by `metadata_display.py`/`metadata_form.py`
  (`pipes/family/helpers/schema_introspection.py`), rather than re-validating stored
  metadata through Pydantic on every read — some stored items may predate a schema change
  and shouldn't 500 a browse page.
- Per-example `category`/`provider`/`private`/`NDA` overrides must be real, documented
  Optional schema fields (not read around the schema) — `EntityVersion.metadata` is
  persisted through Pydantic validation at submit time (ADR 0008), so an unrecognized key
  wouldn't reliably survive otherwise.

## Approaches considered (confirmed with user)

**Where the data comes from:** extracted live on each request by walking visible
`catalog_model` items' metadata (no new model/migration/sync job) — consistent with how
`CatalogModelListView`/`CatalogBrowseView` already do in-Python filtering over
`EntityVersion.metadata` at request time. A precomputed index table would scale better but
adds sync-staleness risk that isn't justified at today's catalog sizes.

**How the schema-marker mechanism works:** a field-level `json_schema_extra` marker names
*which generic view* a collection feeds (not what context to pull); a small per-family
Python function, registered on that family's validator class, builds each row's full
context (including the "example's own value, else fall back to the parent block's"
rule). This was chosen over a fully declarative context-path mechanism because that
fallback logic doesn't fit a pure declarative lookup, and future blocks will likely need
their own small bits of per-view logic too.

**Row granularity:** one row per example *occurrence* (model + direction), not deduplicated
across models — because "which other tool already uses this" is itself valuable signal
for the reuse-scouting use case this page serves.

## Design

### 1. Schema changes (IFAC only)

`CatalogDatasetSchema` (`pipes/family/contrib/ifac/schemas/catalog_dataset.py`) is used both
as the standalone `catalog_dataset` entity schema and, today, as the item type of
`GeneralDataDescription.examples`. The four override fields only make sense in the nested
"example" context (there's no enclosing block to override when a dataset is its own
standalone catalog item) — so they go on a new subclass used only there, not on the shared
base class:

```python
# pipes/family/contrib/ifac/schemas/catalog_tool.py (or catalog_dataset.py — builder's call)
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

`GeneralDataDescription.examples` changes its item type to this subclass and gets the
collection-view marker:

```python
examples: list[ExampleDatasetSchema] | None = Field(
    title="examples",
    default=None,
    description="An optional list of example datasets that have been used for this category of input data.",
    json_schema_extra={"pipes_collection_view": "catalog_data_examples"},
)
```

`ExampleDatasetSchema` is a strict superset of `CatalogDatasetSchema`, so this is backward
compatible with every already-submitted example.

This is the *only* schema annotation the mechanism needs. Everything else (which field
holds the enclosing `GeneralDataDescription`, whether the model is an `Input` or `Output`,
etc.) is derived structurally by the walker, using the same kind of type-shape
introspection `schema_introspection.py` already does — not by further markers.

### 2. Generic collection walker (new, reusable)

New module `pipes/family/helpers/schema_collections.py`, alongside the existing
`schema_introspection.py`/`metadata_form.py`/`metadata_display.py`, reusing
`extract_base_model_classes`, `is_list_annotation`, `list_item_annotation`,
`non_none_union_args`:

```python
def walk_collection_view(schema_class, meta: dict, view_name: str, build_row) -> list:
    """Recursively walk `meta` guided by `schema_class`'s own field declarations
    (never the field's runtime value shape alone), looking for list fields whose
    Field(json_schema_extra={"pipes_collection_view": view_name}) matches.

    For every item in a matching list, calls build_row(item: dict, ancestors: list[Frame])
    and collects non-None results. `ancestors` is the chain of enclosing frames from the
    schema root down to (not including) the matching list field — each a
    {'field_name', 'value', 'schema_class'} dict — so build_row can read sibling/ancestor
    context (e.g. the enclosing block's own fields) without the walker knowing anything
    about what that context means.

    Recursion into nested models happens regardless of any marker — the marker only says
    "collect items from this particular list," not "stop looking elsewhere."
    """
```

This operates on raw dicts shaped by the schema's type annotations (mirroring
`metadata_display.py`'s existing approach), not on a fully re-validated Pydantic instance —
so a stored item that's slightly stale relative to the current schema still gets walked
rather than raising.

### 3. Per-family extractor registration (reuses the existing validator-dispatch pattern)

Family validators already expose `CATALOG_KIND_VALIDATORS` (resolved via
`pipes/family/utils.py:get_catalog_schema_class(family, kind)`). Add a parallel,
optional attribute, `COLLECTION_VIEW_EXTRACTORS: dict[str, Callable]`, and a parallel
resolver:

```python
# pipes/family/utils.py
def get_collection_view_extractor(family, view_name):
    validator_class = get_validator_class(family)
    extractors = getattr(validator_class, 'COLLECTION_VIEW_EXTRACTORS', {})
    return extractors.get(view_name)
```

`IfacValidator.COLLECTION_VIEW_EXTRACTORS = {'catalog_data_examples': extract_catalog_data_example_row}`.
`DefaultValidator` declares none (or omits the attribute — `getattr(..., {})` covers that).

`extract_catalog_data_example_row(example: dict, ancestors) -> dict`, defined alongside
the IFAC family's own code (e.g. `pipes/family/contrib/ifac/collection_views.py`):

- Finds the nearest ancestor frame whose `schema_class` is `GeneralDataDescription` → `gdd`.
- Finds the root-level frame whose `field_name` is `'inputs'` or `'outputs'` → `direction`.
  This is purely positional — which top-level block of the model's metadata the example's
  ancestor chain passed through — never a field read off the example or the
  `general_data_description` itself; neither `ExampleDatasetSchema` nor
  `GeneralDataDescription` declares any such field.
- Builds and returns a row dict:
  - `name`, `display_name`, `description`, `version`, `data_format`, `resource_url`,
    `model_years`, `weather_years`, `units`, `scenarios` — straight from `example`.
  - `location_type`/`location_display` — from `example.get('location')`: a dict with
    `system_type` → that value is the location type (free text, faceted the same way the
    existing `type`/`format` facets already work elsewhere in the catalog app — distinct
    values computed from what's actually present, not a fixed enum); a bare string →
    synthetic bucket `"Unstructured (string)"`; missing → `"Not specified"`.
  - `category`/`provider`/`private`/`NDA` — the example's own value if not `None`, else the
    enclosing `gdd`'s value (the override-with-fallback rule).
  - `data_description_name` — `gdd.get('name')`, for row context/grouping.
  - `direction` — `'input'` or `'output'`.

This is the only IFAC-specific code in the whole mechanism. A future view over a different
block (IFAC or another family) means: mark that field, write one function shaped like this
one, register it in that family's `COLLECTION_VIEW_EXTRACTORS`, and write its own thin view
— `schema_collections.py` and the catalog view pattern below don't change.

### 4. `CatalogExamplesView` (new)

`pipes/catalog/views/CatalogExamplesView.py`, `GET /catalogs/<pk>/examples/`
(`catalog_examples`) — anonymous-reachable, same as `CatalogBrowseView`. `private`/`NDA`
describe whether the *described dataset itself* is private/requires an NDA to access — not
whether its metadata is restricted; if the parent model is approved for public viewing, its
full metadata (examples included) is visible and searchable to everyone, same as any other
field on that model's detail page today. So there's no extra gating beyond the normal
curated/`approved_public` rule already applied to the model:

- Resolve `catalog` via `get_visible_catalogs(request.user)` (same gate as
  `CatalogBrowseView`), 404 if not visible. Compute `is_public_view = not
  request.user.is_authenticated`, threaded into the template the same way
  `CatalogBrowseView`/`CatalogModelDetailView` already do.
- Resolve visible `catalog_model` items via `get_visible_catalog_items(user, 'catalog_model',
  curated_only=False, require_binding_for_uncurated=True,
  require_approved_public=is_public_view)` — the same Inventory-visibility semantics as ADR
  0026 (any RBAC-bound member sees every item regardless of curation status; an uncurated
  item in a merely-public catalog stays hidden without an actual binding), with
  `require_approved_public` additionally forcing anonymous visitors down to only
  curated-and-`approved_public` items — i.e. exactly "published/public models within public
  catalogs." `require_binding_for_uncurated=True` doesn't accept a `catalog=` argument (it's
  deliberately catalog-agnostic — see `get_visible_catalog_items`'s guard), so scope to this
  catalog by chaining `.filter(catalogs=catalog)` on the returned queryset afterward, exactly
  as `CatalogModelListView`'s existing Inventory section already computes this same set
  catalog-agnostically before narrowing elsewhere. This inherits that section's existing,
  already-accepted looseness (the "curated" half of the union is "curated in *some*" catalog
  the item belongs to, not necessarily this one) — not a new issue this feature introduces.
- Compute a per-row `detail_viewable` flag exactly mirroring `CatalogModelDetailView`'s own
  access check for the current user (anonymous or authenticated) — same guard ADR 0026 added
  to the Inventory table for the identical reason. The template only links a row's Model
  column through `CatalogModelDetailView` when this is true; otherwise plain text, so this
  page never produces a 404.
- For each item: resolve `schema_class = get_catalog_schema_class(item.entity.family,
  'catalog_model')` and `extractor = get_collection_view_extractor(item.entity.family,
  'catalog_data_examples')`. If there's no extractor (e.g. default family), that item
  contributes zero rows — no special-casing of "IFAC only" anywhere in the view. Otherwise
  call `walk_collection_view(schema_class, item.entity_version.metadata,
  'catalog_data_examples', extractor)` and tag each returned row with `model_item`,
  `model_name`, `model_type = metadata.get('type')`.
- Resolve each model's `CatalogGroup` membership within this catalog (same
  grouped/ungrouped lookup `CatalogBrowseView` already does) and tag rows accordingly.
- Flatten into one `rows` list; compute facet option lists from the full unfiltered set:
  `location_types`, `categories`, `providers`, `model_types`, `group_options` (+
  `'ungrouped'`), `direction` (Input/Output), plus tri-state (Yes/No/Any) facets for
  `private`/`NDA`.
- Apply `q` (substring match over each row's joined searchable text) and selected facets
  (multi-select via `request.GET.getlist`), mirroring `CatalogBrowseView`'s querystring/
  active-filter-chip/clear-filters helper pattern exactly.
- Render `catalog-examples.html`.

### 5. Template `catalog-examples.html`

Mirrors `catalog-browse.html`'s structure: breadcrumb (`Catalog name → Examples`), a
search box plus facet pills (Direction [Input/Output], Location Type, Category, Provider,
Model Type, Group, Private, NDA), an active-filter-chip row with per-chip remove links, and
a table: Example name · Category · Provider · Location (type + value) · Private/NDA badges
· Direction badge · Model (links to `CatalogModelDetailView` when `detail_viewable`, else
plain text) · Group badge(s). `left_sidebar_hidden`/anonymous layout follows the same
pattern as `catalog-browse.html`.

### 6. Entry points

Add an "Examples" button next to the existing "Browse" button in both `catalog-detail.html`
(login-required Manage page) and `catalog-browse.html` (anonymous-reachable for public
catalogs) toolbars, linking to `catalog_examples` — shown unconditionally, same as "Browse"
is today. Browse is the entry point anonymous visitors actually have, so it needs the link
too, not just Manage.

### 7. ADR

This introduces an architecturally significant, reusable mechanism plus a new page. Per
CLAUDE.md §4/§5, write `docs/ADRs/0028-catalog-examples-browser.md` documenting the
`json_schema_extra={"pipes_collection_view": ...}` convention, the generic walker, the
per-family extractor-registration pattern, and the new view/URL; add its row to
`docs/claude/04-adrs-table.md`; update the catalog section of `docs/claude/02-project-modules.md`.
This is the first task in the implementation plan, before any code changes.

## What's left to the builder

- Exact UI copy/icons/badge styling — follow `catalog-browse.html`'s existing visual
  conventions.
- `location_type` facet value comparison is case-sensitive-as-entered (no normalization) —
  consistent with how the existing `type`/`format` facets behave; flag if that's wrong.
- Private/NDA render as a three-way pill (Yes/No/Any), not two independent checkboxes.
