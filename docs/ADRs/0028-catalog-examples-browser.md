# ADR 0028 — Catalog Examples Browser

**Date:** 2026-11-18
**Updated:** 2026-11-18
**Status:** Accepted

---

## Context

Within one catalog, IFAC `catalog_model` entries (tools) each declare `inputs`/`outputs`,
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
some other repeated block nested in a catalog schema (IFAC or any other family) should be
buildable the same way, triggered by markers on the Pydantic schema rather than new
hardcoded field-name logic per view.

---

## Decision

### 1. `json_schema_extra={"pipes_collection_view": "<view_name>"}` marker convention

A list field that should be flattened into a browsable collection view is marked with a
`json_schema_extra` key, `pipes_collection_view`, naming the view it feeds — e.g.
`GeneralDataDescription.examples` carries
`json_schema_extra={"pipes_collection_view": "catalog_data_examples"}`. The marker names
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
`Field(json_schema_extra={"pipes_collection_view": view_name})` matches `view_name`. It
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

`IfacValidator.COLLECTION_VIEW_EXTRACTORS` registers
`{'catalog_data_examples': extract_catalog_data_example_row}`, with the function itself
defined alongside the IFAC family's own code
(`pipes/family/contrib/ifac/collection_views.py`). This function — reading the
`general_data_description`/`examples`/`category` field names, and the positional
`inputs`/`outputs` distinction, directly — is the *only* place in the entire mechanism
where IFAC-specific field names appear. Neither `schema_collections.py` nor the catalog
view built on it ever hardcodes an IFAC field name; adding a second collection view (IFAC
or any other family) means marking a field, writing one extractor function shaped like
this one, registering it in that family's `COLLECTION_VIEW_EXTRACTORS`, and writing a
thin view — the generic walker and the dispatch pattern do not change.

### 4. `ExampleDatasetSchema` is a dedicated subclass, not an extension of `CatalogDatasetSchema`

`CatalogDatasetSchema` (`pipes/family/contrib/ifac/schemas/catalog_dataset.py`) serves as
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

### 5. `CatalogExamplesView` visibility: Inventory-style binding visibility, scoped post-hoc to one catalog

`CatalogExamplesView` (`GET /catalogs/<pk>/examples/`, `catalog_examples`) resolves its
catalog via `get_visible_catalogs(request.user)` — the same gate `CatalogBrowseView`
uses — and 404s if the catalog isn't visible. It resolves the `catalog_model` items it
walks via `get_visible_catalog_items(user, 'catalog_model', curated_only=False,
require_binding_for_uncurated=True, require_approved_public=is_public_view)` — the same
Inventory-visibility semantics introduced by ADR 0026 (any RBAC-bound member sees every
item regardless of curation status; an uncurated item in a merely-public catalog stays
hidden without an actual binding). Because `get_visible_catalog_items` does not accept a
`catalog=` argument when `require_binding_for_uncurated=True` (that flag is deliberately
catalog-agnostic), the view narrows the resulting queryset to this one catalog
afterward by filtering on `catalogs=catalog`.

That call's "curated" half is itself catalog-agnostic ("curated in *some* catalog the
item belongs to"), which is acceptable for `CatalogModelListView`'s Inventory section (no
catalog in scope there) but not for a page scoped to one catalog. The view therefore
applies a per-item inclusion check matching `CatalogBrowseView`'s per-catalog curation
rule: an item contributes rows only if the viewer is RBAC-bound to it (superuser, or
`get_user_role_on_catalog_item(user, item)` is not `None` — Inventory semantics, every
item regardless of curation status), or it is curated in *this* catalog
(`CatalogCurationItem(catalog=catalog, status='curated')`) and, for an anonymous viewer,
also `approved_public`. An item curated in catalog A but merely an uncurated member of
public catalog B never shows its examples on B's page to an unbound viewer. The same
`role` lookup also feeds `detail_viewable` below.

Each row additionally carries a `detail_viewable` flag, computed per row to exactly
mirror `CatalogModelDetailView`'s own access check for the current user — the same guard
ADR 0026 added to the Inventory table for the identical reason. The template links a
row's Model column through `CatalogModelDetailView` only when `detail_viewable` is true;
otherwise it renders plain text, so this page never produces a 404 by linking somewhere
the viewer cannot actually reach.

### 6. Anonymous access: `private`/`NDA` describe the dataset, not a metadata-access restriction

`CatalogExamplesView` is anonymous-reachable, the same as `CatalogBrowseView`. For an
anonymous visitor, `require_approved_public=True` on the `get_visible_catalog_items` call
plus the per-catalog inclusion check in §5 restrict the underlying model set to items
curated in *this* public catalog and `approved_public` — the same rule `CatalogBrowseView`
already applies. Beyond that single gate,
there is no extra restriction tied to an individual example's `private`/`NDA` flags:
those fields describe whether the *described dataset itself* is private or requires an
NDA to obtain, not whether its metadata is restricted from view. If the owning model is
approved for public viewing, all of its examples — private or NDA-flagged ones included —
are fully visible and searchable to everyone, exactly as any other field on that model's
detail page already is today.

### 7. Non-goals

This feature adds no new DB model or migration — examples are extracted live from
`EntityVersion.metadata` on each request, the same in-Python, request-time approach
`CatalogModelListView`/`CatalogBrowseView` already use for filtering; a precomputed index
table would scale better but introduces sync-staleness risk not justified at today's
catalog sizes. There is no example detail page — an example is nested metadata on a
model, not a first-class entity, so a row links back to the owning model's existing
detail page, and editing continues to go through the existing schema-driven
`CatalogItemEditView` form on that model. There is no pagination in this first version,
consistent with the existing `CatalogModelListView`/`CatalogBrowseView` pages, which also
do not paginate; this is revisited only if performance proves this to be a problem in
practice.

---

## Consequences

- A second collection view, for a different nested block in IFAC or another family,
  requires only: a `pipes_collection_view` marker on the relevant schema field, one
  extractor function shaped like `extract_catalog_data_example_row`, an entry in that
  family's `COLLECTION_VIEW_EXTRACTORS`, and a thin view calling `walk_collection_view`
  with that view name — `schema_collections.py`, `family/utils.py`, and the catalog view
  pattern established here do not need to change.
- `pipes/family/helpers/schema_collections.py` is a new module, alongside
  `schema_introspection.py`/`metadata_form.py`/`metadata_display.py`, reusing the same
  introspection primitives rather than duplicating them.
- `pipes/family/contrib/ifac/collection_views.py` is a new module holding the one
  IFAC-specific extractor function; it is the only place in the mechanism where
  `general_data_description`/`examples`/`category`/`provider`/`private`/`NDA`/
  `inputs`/`outputs` field names appear in code driving this feature.
- The item type of `GeneralDataDescription.examples` is `ExampleDatasetSchema`, a strict
  superset of `CatalogDatasetSchema`; this is additive and backward compatible with
  already-submitted metadata.
- The default family's catalogs show an empty Examples page, since `DefaultValidator`
  declares no `COLLECTION_VIEW_EXTRACTORS` entry for `catalog_data_examples` — no
  special-casing of "IFAC only" is needed anywhere in `CatalogExamplesView` itself.
- Visibility for this page reuses, rather than introduces, RBAC semantics: the same
  `get_visible_catalog_items`/`get_visible_catalogs` calls and `detail_viewable` guard
  pattern established by ADR 0025/0026 govern who sees which rows and which rows link to
  a model's detail page.
