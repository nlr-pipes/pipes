---
title: CatalogListView
date: 2026-06-25
status: approved
---

## Overview

A list page for `Catalog` container objects at `/catalog/catalogs/`. Authenticated users see all catalogs they have access to. The page supports two layouts — list (default) and grid — toggled via `?view=` query param.

---

## URL & View

| | |
|---|---|
| URL | `GET /catalog/catalogs/` |
| View | `CatalogListView` in `pipes/catalog/views/CatalogListView.py` |
| URL name | `catalog_list` |
| Auth | `LoginRequiredMixin` — no anonymous access |
| Template | `catalog-catalog-list.html` |

---

## Visibility Logic

New helper `get_visible_catalogs(user)` in `pipes/catalog/utils.py`:

```python
def get_visible_catalogs(user):
    """Return Catalog queryset visible to user."""
    if user.is_superuser:
        return Catalog.objects.all()

    from pipes.access.models import GroupResourceBinding, UserResourceBinding
    ct = ContentType.objects.get_for_model(Catalog)

    direct_ids = UserResourceBinding.objects.filter(
        user=user, content_type=ct,
    ).values_list('object_id', flat=True)

    group_ids = GroupResourceBinding.objects.filter(
        content_type=ct,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)

    return Catalog.objects.filter(
        Q(is_public=True) | Q(pk__in=direct_ids) | Q(pk__in=group_ids)
    ).distinct()
```

---

## Context

`CatalogListView.get_context_data` returns:

| Key | Value |
|-----|-------|
| `catalogs` | List of `Catalog` objects, each annotated with `total_items` and `total_groups` |
| `total_count` | Total visible catalogs |
| `view_mode` | `'list'` or `'grid'` (from `?view=`, default `'list'`) |

Annotation done in Python after queryset materialisation:
```python
for cat in catalogs:
    cat.total_items = cat.items.count()
    cat.total_groups = cat.groups.count()
```

---

## Page Header

```
[Catalogs]                                    [⊞ Grid] [☰ List]  [+ Catalog]
N catalogs
```

- Heading: "Catalogs", subtitle: `N catalog{{ N|pluralize }}`
- View toggle: two `btn-sm` buttons — `fa-table-cells` (grid) and `fa-list` (list); active button uses `btn-secondary`, inactive uses `btn-outline-secondary`; each links to `?view=grid` / `?view=list`
- `+Catalog` button: blue (`#0079C2`), links to `#` placeholder

---

## List View (default, `?view=list`)

`k-table` with columns:

| Column | Content |
|--------|---------|
| Name | `<a href="#">{{ catalog.name }}</a>` |
| Description | `{{ catalog.description|truncatechars:80 }}` or `—` |
| Visibility | Public badge or Private badge |
| Items | `{{ catalog.total_items }}` |
| Groups | `{{ catalog.total_groups }}` |
| Created by | `{{ catalog.created_by.get_full_name\|default:catalog.created_by.email\|default:"—" }}` |
| Created | `{{ catalog.created_at\|date:"Y-m-d" }}` |

Empty state: "No catalogs yet. Create one with + Catalog."

---

## Grid View (`?view=grid`)

Same `.catalog-card-grid` pattern as `CatalogModelListView`:

Each card:
- Avatar: blue `fa-layer-group` icon
- Name: linked to `#`
- Description: 2-line clamp
- Badges: Public/Private
- Footer stats: `fa-cube` N items · `fa-object-group` N groups · created date

---

## Sidebar

`catalog-left-sidebar.html`: update the "Catalogs" link from `href="#" class="nav-link disabled"` to `href="{% url 'catalog_list' %}" class="nav-link {% if ... %}active{% endif %}"`. Active condition: `request.resolver_match.url_name == 'catalog_list'`.

---

## Breadcrumb

`Catalog / Catalogs`

---

## Files

| Action | File |
|--------|------|
| Create | `pipes/catalog/views/CatalogListView.py` |
| Modify | `pipes/catalog/views/__init__.py` — add `CatalogListView` export |
| Modify | `pipes/catalog/urls.py` — add `catalog/catalogs/` route |
| Modify | `pipes/catalog/utils.py` — add `get_visible_catalogs(user)` |
| Create | `pipes/catalog/templates/catalog-catalog-list.html` |
| Modify | `pipes/catalog/templates/catalog-left-sidebar.html` — activate Catalogs link |
| Create | `pipes/catalog/tests/test_catalog_list_view.py` |
