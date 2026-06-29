# Docs System Design — ADR 0013

**Date:** 2026-06-29  
**Status:** Draft

---

## Overview

The PIPES docs system is built on Wagtail CMS served at `/docs/`. This spec covers three features:

1. **Schema auto-discovery** — left sidebar schema links generated automatically from `family/contrib/*/schemas/*.py`
2. **Left sidebar inline management** — superusers manage FullDoc links directly in the sidebar UI
3. **Right sidebar SideDoc attachment** — superusers attach a `SideDoc` page to any Django view inline; content renders for all users on that view

---

## 1. Schema Auto-Discovery

### Goal

Replace the old `registry.py` / `SCHEMA_REGISTRY` hardcoded approach. Schema docs are always in sync with the codebase; no code change required to expose a new schema.

### Mechanism

At Django startup (`docs/apps.py` `ready()`), scan all modules matching:

```
pipes/family/contrib/*/schemas/*.py
```

For each module, import it and collect every class that:
- Is a subclass of `pydantic.BaseModel`
- Is defined in that module (not imported from elsewhere — checked via `cls.__module__`)

Group results by family name (the `*` segment of the path). Store in a module-level `SCHEMA_REGISTRY` dict:

```python
SCHEMA_REGISTRY = {
    "default": [
        {"name": "ProjectSchemaV1", "model": ProjectSchemaV1, "file": "project"},
        {"name": "Milestone", "model": Milestone, "file": "project"},
        {"name": "Assumption", "model": Assumption, "file": "project"},
        ...
    ],
    "ifac": [
        {"name": "Tool", "model": Tool, "file": "tool"},
        ...
    ],
}
```

This registry is read at request time by `SchemaDoc` views. The old `docs/registry.py` file is deleted.

### URL Routes

`SchemaDoc` (Wagtail `RoutablePageMixin` page, `max_count=1`) handles:

- `/docs/schemas/` — index: lists all families and their schema classes
- `/docs/schemas/{family}/{class_name}/` — detail: field table for one schema class

The detail route is a single dynamic `@path('<str:family>/<str:class_name>/')` handler that looks up `SCHEMA_REGISTRY[family]` and finds the matching class by name, raising `Http404` if not found.

### Data Extraction

The existing `get_pydantic_model_schema_data(pydantic_model)` utility in `docs/utils.py` is reused unchanged to produce field table rows.

---

## 2. Left Sidebar — Inline Management

### Goal

PIPES superusers manage the FullDoc link list directly in the left sidebar without visiting Wagtail Admin.

### Data Model

`DocsMenu` and `DocsMenuItem` models are kept as-is. `DocsMenuItem` inherits from Wagtail's `Orderable` (providing `sort_order`), and has `name`, `link` (FK → `FullDoc` page), and `page` (FK → `DocsMenu`). The Wagtail `@register_snippet` decoration on `DocsMenu` is removed — these models are no longer managed via Wagtail Admin.

### Template

`docs-left-sidebar.html` renders two sections:

**FullDoc Links section:**
- For all users: ordered list of `DocsMenuItem` entries, each as a nav link
- For superusers only: drag handle on each item, "×" remove button per item, and an "＋ Add Link" button at the bottom

**Schemas section:**
- Always visible to all users, no admin controls (derived from code)
- Grouped by family, each family collapsible (Bootstrap collapse or Alpine.js `x-show`)
- Each schema class links to `/docs/schemas/{family}/{ClassName}/`
- Active state matched by `request.path`

### Inline Editing — FullDoc Links

All controls are superuser-only (`{% if request.user.is_superuser %}`). Each action is an HTMX call that re-renders the sidebar partial on success.

**Add link** — a small inline form (name text input + Wagtail page chooser for `FullDoc` pages) rendered below the list. `POST /docs/sidebar/left/items/` creates a new `DocsMenuItem` appended to the end.

**Reorder** — drag-and-drop via SortableJS (to be added as a vendored JS dependency). On drop, `PATCH /docs/sidebar/left/items/reorder/` receives an ordered list of item IDs and updates `sort_order` fields.

**Remove** — "×" button per item. `DELETE /docs/sidebar/left/items/<id>/` deletes the `DocsMenuItem`.

### Page Chooser Widget

The "Add Link" form uses a simple `<select>` of published `FullDoc` pages (fetched via a small HTMX GET to `/docs/sidebar/left/pages/`) rather than the full Wagtail `AdminPageChooser`, to avoid pulling in Wagtail admin JS outside the admin UI.

---

## 3. Right Sidebar — SideDoc Attachment

### Goal

Any Django view can have a `SideDoc` page attached to it. The attachment is managed inline by superusers directly in the right sidebar. The SideDoc content renders for all authenticated users on that view.

### Data Model

New model `ViewSideDocBinding`:

```python
class ViewSideDocBinding(models.Model):
    view_name = models.CharField(max_length=200, unique=True)
    page = models.ForeignKey(
        "SideDoc",
        on_delete=models.SET_NULL,
        null=True,
        related_name="bindings",
    )

    class Meta:
        db_table = "pipes_docs_view_sidedoc_binding"
```

`view_name` stores the Django URL name (e.g. `"project_overview"`), not the Python class name. This means renaming a view class has no impact; only renaming the URL `name=` parameter in `urls.py` would break a binding.

### Orphaned Binding Warning

When a binding exists whose `view_name` does not resolve in Django's URL resolver (`django.urls.reverse()` raises `NoReverseMatch`), superusers see a warning badge in the right sidebar:

> ⚠ Orphaned binding: `old_view_name` — the URL name no longer exists. Detach and reattach to fix.

Non-superusers see nothing (the SideDoc content simply does not render).

### Context Processor

`docs/context_processors.py` runs on every authenticated request:

```python
def side_doc_context(request):
    view_name = getattr(getattr(request, "resolver_match", None), "view_name", None)
    if not view_name:
        return {}
    binding = ViewSideDocBinding.objects.filter(view_name=view_name).select_related("page").first()
    return {
        "side_doc_page": binding.page if binding else None,
        "side_doc_view_name": view_name,
        "side_doc_binding_orphaned": _is_orphaned(binding) if binding else False,
    }
```

Registered in `settings/base.py` alongside `active_family_context`.

### `base.html` Right Sidebar Block

The `{% block right_sidebar %}` in `base.html` renders:

1. If `side_doc_binding_orphaned` and `request.user.is_superuser`: warning badge
2. If `side_doc_page`: render `side_doc_page.content` (via `{{ side_doc_page.content }}`)
3. If `request.user.is_superuser`: inline chooser controls (see below)
4. If no content and not superuser: `right_sidebar_hidden = True` (set by context processor), hiding the panel entirely. Note: `ContextMixin._set_sidebar_context` in the docs app already sets `right_sidebar_hidden`/`right_sidebar_expanded` for Wagtail pages — the context processor must not override these for Wagtail page views; it should only set `right_sidebar_hidden = True` for non-docs views where no binding exists.

### Inline Chooser Controls (Superuser Only)

Rendered at the bottom of the right sidebar:

- A `<select>` or searchable dropdown of published `SideDoc` pages (fetched via HTMX GET to `/docs/sidebar/right/pages/`)
- **"Attach"** button — `POST /docs/sidebar/right/binding/` with `{view_name, page_id}` — creates or updates the binding
- **"Detach"** button (shown only when a binding exists) — `DELETE /docs/sidebar/right/binding/<view_name>/` — removes the binding

Both actions return an HTMX partial that re-renders the right sidebar content.

---

## 4. New Endpoints

All endpoints require `request.user.is_superuser`, returning HTTP 403 otherwise.

| Method | URL | Action |
|--------|-----|--------|
| `GET` | `/docs/sidebar/left/pages/` | List published `FullDoc` pages for chooser |
| `POST` | `/docs/sidebar/left/items/` | Create `DocsMenuItem` |
| `PATCH` | `/docs/sidebar/left/items/reorder/` | Reorder `DocsMenuItem` list |
| `DELETE` | `/docs/sidebar/left/items/<id>/` | Delete `DocsMenuItem` |
| `GET` | `/docs/sidebar/right/pages/` | List published `SideDoc` pages for chooser |
| `POST` | `/docs/sidebar/right/binding/` | Create/update `ViewSideDocBinding` |
| `DELETE` | `/docs/sidebar/right/binding/<view_name>/` | Delete `ViewSideDocBinding` |

All POST/PATCH/DELETE responses are HTMX partials re-rendering the relevant sidebar fragment.

---

## 5. Cleanup

- `docs/registry.py` — deleted
- `SCHEMA_REGISTRY` import in `docs/models.py` — removed
- `SchemaDoc` hardcoded `@path('project/')` and `@path('project_run/')` routes — replaced with single dynamic route
- `DocsMenu` Wagtail `@register_snippet` — removed

---

## 6. Files Affected

| File | Change |
|------|--------|
| `docs/apps.py` | Add `ready()` with schema auto-discovery |
| `docs/models.py` | Add `ViewSideDocBinding`; remove `SCHEMA_REGISTRY` import; remove `@register_snippet` on `DocsMenu`; update `SchemaDoc` routes |
| `docs/utils.py` | Add `_is_orphaned(binding)` helper; keep `get_pydantic_model_schema_data` |
| `docs/context_processors.py` | New — `side_doc_context` |
| `docs/views/` | New — all 7 sidebar management endpoints |
| `docs/urls.py` | New — wire sidebar endpoints |
| `docs/registry.py` | Deleted |
| `docs/templates/docs-left-sidebar.html` | Rewrite — inline superuser controls + dynamic schema section |
| `docs/templates/full-doc-page.html` | No change |
| `docs/templates/side-doc-page.html` | No change |
| `docs/templates/schema-doc-index-page.html` | Update — use auto-discovered registry |
| `docs/templates/schema-doc-detail-page.html` | No change |
| `pipes/home/templates/base.html` | Update right sidebar block for SideDoc rendering + superuser controls |
| `pipes/settings/base.py` | Register `side_doc_context` context processor |
| `docs/migrations/` | New migration for `ViewSideDocBinding` |
