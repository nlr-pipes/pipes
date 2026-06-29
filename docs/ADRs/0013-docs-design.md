# ADR 0013 — Docs System Design

**Status:** Accepted  
**Updated:** 2026-06-29

## Context

The PIPES application includes a Wagtail-based documentation system at `/docs/`. Three capabilities were needed: auto-generated schema reference pages for all Pydantic models in `family/contrib/*/schemas/`, inline superuser management of the left sidebar FullDoc link list, and per-view right sidebar help content via a new `ViewSideDocBinding` model.

## Decision

**Schema auto-discovery:** At startup (`DocsConfig.ready()`), `pipes/docs/schema_registry.py` scans all `pipes/family/contrib/*/schemas/*.py` modules and collects every `BaseModel` subclass defined in that module (filtered by `cls.__module__`). Results are stored in a module-level `SCHEMA_REGISTRY` dict keyed by family name. `SchemaDoc` (Wagtail `RoutablePageMixin` page, `max_count=1`) serves `/docs/schemas/` (index) and `/docs/schemas/{family}/{class_name}/` (detail) using a single dynamic `@path` route. The old hardcoded `docs/registry.py` is deleted.

**Left sidebar inline management:** `DocsMenu`/`DocsMenuItem` models are retained (with `Orderable.sort_order`). The Wagtail `@register_snippet` on `DocsMenu` is removed. Superusers see drag-to-reorder handles (SortableJS, vendored at `static/vendor/Sortable.min.js`), per-item remove buttons, and an "Add Link" form, all within `docs-left-sidebar.html`. HTMX endpoints at `/docs/sidebar/left/` handle create, reorder, and delete. The schema section below the FullDoc links is generated from `SCHEMA_REGISTRY`, grouped by family, collapsible per family.

**Right sidebar SideDoc attachment:** `ViewSideDocBinding` (`db_table = pipes_docs_view_sidedoc_binding`) maps a Django URL name (e.g. `"project_overview"`) to a `SideDoc` page. The `side_doc_context` context processor (registered in `settings/base.py`) runs on every request and injects `side_doc_page`, `side_doc_view_name`, `side_doc_binding_orphaned`, and `side_doc_pages` into every template context. `base.html`'s right sidebar renders `side_doc_page.content` when a binding exists. Superusers always see an inline chooser (select + Attach/Detach buttons) in the right sidebar, backed by HTMX endpoints at `/docs/sidebar/right/`. When a binding's `view_name` no longer resolves (`NoReverseMatch`), superusers see a warning badge. The context processor avoids overriding `right_sidebar_hidden` for Wagtail page views (where `ContextMixin` already manages sidebar state). All inline management requires `request.user.is_superuser`.

## Consequences

- Schema docs are always in sync with code; new schemas appear automatically on next restart.
- `DocsMenu`/`DocsMenuItem` are still the data model but are no longer accessible via Wagtail Admin.
- Renaming a Django URL name (the `name=` parameter in `urls.py`) orphans any binding for that view; superusers see a warning badge and can reattach.
- Renaming a Python view class name has no effect on bindings.
