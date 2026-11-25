# ADR 0013 — Docs System Design

**Status:** Accepted  
**Updated:** 2026-06-30

## Context

The PIPES application includes a Wagtail-based documentation system at `/docs/`. Three capabilities were needed: auto-generated schema reference pages for all Pydantic models in `family/contrib/*/schemas/`, inline superuser management of the left sidebar FullDoc link list, and per-view right sidebar help content via a new `ViewSideDocBinding` model.

## Decision

**Schema auto-discovery:** At startup (`DocsConfig.ready()`), `pipes/docs/registry.py` scans all `pipes/family/contrib/*/schemas/*.py` modules and collects every `BaseModel` subclass defined in that module (filtered by `cls.__module__`). A post-processing pass marks each entry `is_top_level=True` if no other schema in the same family references it as a field type — only top-level schemas appear in the left sidebar. Results are stored in a module-level `SCHEMA_REGISTRY` dict keyed by family name. `SchemaDoc` (Wagtail `RoutablePageMixin` page, `max_count=1`) serves `/docs/schemas/` (index) and `/docs/schemas/{family}/{class_name}/` (detail) using a single dynamic `@path` route.

**Left sidebar inline management:** `DocsMenu`/`DocsMenuItem` models (with `Orderable.sort_order`) drive FullDoc links. Superusers see drag-to-reorder handles (SortableJS), per-item delete buttons, and an "Add Link" form, all within `docs-left-sidebar.html`. HTMX endpoints at `/docs/sidebar/left/` handle create, reorder, and delete. Below the FullDoc links, a Schemas section groups top-level schemas by family under collapsible toggles. Superuser-only management areas (Add Link on left, Attach/Detach on right) are rendered inside a visually distinct admin-panel box so they stand apart from regular content.

**Right sidebar SideDoc attachment:** `ViewSideDocBinding` (`db_table = pipes_docs_view_sidedoc_binding`) maps a string key to a `SideDoc` page. For regular Django views the key is the URL name (e.g. `"catalog"`); for Wagtail CMS views (which all share `wagtail_serve`) the key is `request.path` stripped of trailing slash. The `side_doc_context` context processor (registered in `settings/base.py`) runs on every request and injects `side_doc_page`, `side_doc_view_name`, `side_doc_binding_orphaned`, and `side_doc_pages`. highlight.js CSS and scripts are loaded unconditionally in `base.html`; a `htmx:afterSwap` listener re-runs `hljs.highlightElement()` on `pre code` blocks inside `#right-sidebar-body` after HTMX swaps so code blocks render correctly when a SideDoc is attached without a page refresh. The right sidebar delete URL uses `<path:view_name>` (not `<str:view_name>`) so path-based Wagtail binding keys containing slashes can be deleted. A global `htmx:configRequest` listener in `base.html` injects `X-CSRFToken` as a header on every HTMX request so DELETE requests pass Django's CSRF check. All doc page types set `right_sidebar_hidden=True` via `ContextMixin._set_sidebar_context` — the right sidebar is only active on non-doc views. `ViewSideDocBinding` is registered in Django Admin for inspection and cleanup.

**Schema field table:** `pipes/docs/utils.py:get_pydantic_model_schema_data()` builds table rows from `model_fields` (not `model_json_schema()` alone) using `PydanticUndefined` to detect fields with no default. `_format_type_annotation()` produces human-readable labels (`str`, `int`, `datetime`, `List[X]`, `Optional[X]`, etc.). Nested schema fields (any field whose annotation contains a `BaseModel` subclass) are rendered as sibling `<tr>` rows in the same table, indented with a left-rail CSS accent line — no nested `<table>` elements. Each nested row shows field name, required/optional badge, type, description, and default, consistent with parent rows. The schema detail page renders `page.content` only on the index route, not on individual detail pages.

**Page types and styling:** Four Wagtail page types — `HomeDoc`, `FullDoc`, `SideDoc`, `SchemaDoc` — all use a `ContentBlock` StreamField (`blocks.py`: `HeadingBlock`, `RichTextBlock`, `CodeBlock`, `CommandBlock`, `ImageBlock`, `CalloutBlock`, `TableBlock`, `EmbedBlock`). All doc pages share a common stylesheet (`pipes/docs/static/css/docs.css`) loaded globally via `base.html`. Code blocks use a custom `wagtailcodeblock/code_block.html` override (highlight.js, atom-one-light theme, `#f6f8fa` background, `#e5e7eb` border); the override is resolved first via `TEMPLATES['DIRS']` pointing to `pipes/docs/templates/`. `WAGTAIL_CODE_BLOCK_LANGUAGES` lists 21 languages; TOML maps to `ini` in the template since highlight.js has no separate TOML grammar. highlight.js CSS and scripts are loaded unconditionally (not gated on `side_doc_page`).

**Unauthenticated layout:** `ContextMixin._set_sidebar_context` sets `left_sidebar_hidden=True` for unauthenticated requests. All doc page templates detect `not request.user.is_authenticated` and render the docs left sidebar inline inside a narrow container, in a flex row beside the content, rather than in the global `#left-sidebar` column. Authenticated users get the standard layout with the sidebar in the global column.

## Consequences

- Schema docs are always in sync with code; new schemas appear automatically on next restart.
- `DocsMenu`/`DocsMenuItem` are the data model for left sidebar links; management is superuser-inline only (no Wagtail Admin snippet).
- For Wagtail CMS pages the binding key is the URL path — attaching a SideDoc to `/docs/some-page/` binds only that exact path.
- For Django views the binding key is the URL name — renaming a `name=` in `urls.py` orphans the binding; superusers see a warning badge and can reattach.
- Stale bindings (e.g. from before the path-based Wagtail fix) are visible and deletable in Django Admin at `/admin/docs/viewsidedocbinding/`.
- `TEMPLATES['DIRS']` must point to `pipes/docs/templates/` (i.e. `os.path.join(APPS_DIR, "docs", "templates")`) so the `wagtailcodeblock` template override takes priority over the package default.
- All catalog views (`CatalogView`, `CatalogModelListView`, `CatalogDatasetListView`) require `LoginRequiredMixin` — catalog data is not publicly accessible.
