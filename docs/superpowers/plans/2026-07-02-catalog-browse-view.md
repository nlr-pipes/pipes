# CatalogBrowseView Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a read-only, full-width `CatalogBrowseView` at `/catalogs/<pk>/browse/` that displays all items in a catalog organized by group, with list/grid toggle and no sidebars.

**Architecture:** A new `CatalogBrowseView` (Django CBV) reuses the same visibility gate as `CatalogDetailView` but strips all edit/access context. A new `catalog-browse.html` template hides both sidebars via context and renders groups + items. A "Browse" button is added to the existing `catalog-detail.html` header.

**Tech Stack:** Django CBV, Django templates, Bootstrap 5, Font Awesome 6.

## Global Constraints

- Django tests run via: `docker compose exec app python manage.py test <path> --settings pipes.settings.local`
- All views use `LoginRequiredMixin` — login required, no anonymous access.
- Visibility gate: `get_visible_catalogs(request.user)` from `pipes/catalog/utils.py`.
- `is_admin`: `request.user.is_superuser or user_has_role_on_object(request.user, catalog, min_level=4)`.
- CSS: load `catalog.css` and `myproject.css` via `{% block extra_styles %}`.
- Left sidebar hidden: set `left_sidebar_hidden=True` in view context (same as `LoginView`).
- Right sidebar hidden: set `right_sidebar_hidden=True` in view context.
- No editing, filtering, pagination, or access management on this view.
- Items link to `catalog_model_detail` (kind=`catalog_model`) or `catalog_dataset_detail` (kind=`catalog_dataset`).
- List view is default (`view_mode='list'`); grid via `?view=grid`.

---

## File Map

| Action | Path | Responsibility |
|--------|------|---------------|
| Create | `pipes/catalog/views/CatalogBrowseView.py` | View logic — fetch catalog, groups, items, view_mode |
| Modify | `pipes/catalog/views/__init__.py` | Import `CatalogBrowseView` |
| Modify | `pipes/catalog/urls.py` | Register `catalog_browse` URL |
| Create | `pipes/catalog/templates/catalog-browse.html` | Full-width browse template |
| Modify | `pipes/catalog/templates/catalog-detail.html` | Add "Browse" button to page header |
| Create | `pipes/catalog/tests/test_catalog_browse_view.py` | Tests for the new view |

---

## Task 1: View + URL + Tests

**Files:**
- Create: `pipes/catalog/views/CatalogBrowseView.py`
- Modify: `pipes/catalog/views/__init__.py`
- Modify: `pipes/catalog/urls.py`
- Create: `pipes/catalog/tests/test_catalog_browse_view.py`

**Interfaces:**
- Produces: `CatalogBrowseView` accessible at `catalog_browse` URL name, context keys: `catalog`, `groups_with_items`, `ungrouped_items`, `is_admin`, `view_mode`, `left_sidebar_hidden`, `right_sidebar_hidden`

- [ ] **Step 1: Write failing tests**

Create `pipes/catalog/tests/test_catalog_browse_view.py`:

```python
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.accounts.models import User
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem
from pipes.domain.models import Entity, EntityVersion
from pipes.family.models import Family


def _make_user(email, superuser=False):
    u = User.objects.create_user(username=email, email=email, password='pw')
    if superuser:
        u.is_superuser = True
        u.is_staff = True
        u.save()
    return u


def _make_catalog_item(family, kind, name, user):
    entity = Entity.objects.create(family=family, kind=kind, name=name)
    ev = EntityVersion.objects.create(entity=entity, version=1, metadata={'name': name})
    item = CatalogItem.objects.create(entity=entity, entity_version=ev, created_by=user)
    return item


class CatalogBrowseViewTests(TestCase):
    def setUp(self):
        self.family = Family.objects.get_or_create(name='default', slug='default')[0]
        self.admin_role = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})[0]
        self.owner = _make_user('owner@example.com')
        self.other = _make_user('other@example.com')

        self.catalog = Catalog.objects.create(name='Test Cat', is_public=False, created_by=self.owner)
        UserResourceBinding.objects.create(
            user=self.owner, content_object=self.catalog, role=self.admin_role
        )

        self.item1 = _make_catalog_item(self.family, 'catalog_model', 'ModelA', self.owner)
        self.item2 = _make_catalog_item(self.family, 'catalog_dataset', 'DatasetB', self.owner)
        self.catalog.items.add(self.item1, self.item2)

        self.group = CatalogGroup.objects.create(catalog=self.catalog, name='Group1', order=1)
        self.group.items.add(self.item1)

        self.url = reverse('catalog_browse', args=[self.catalog.pk])

    def test_redirects_anonymous(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/login', resp['Location'])

    def test_404_for_non_visible_catalog(self):
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 404)

    def test_owner_can_browse(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)

    def test_context_keys_present(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertIn('catalog', resp.context)
        self.assertIn('groups_with_items', resp.context)
        self.assertIn('ungrouped_items', resp.context)
        self.assertIn('is_admin', resp.context)
        self.assertIn('view_mode', resp.context)
        self.assertTrue(resp.context['left_sidebar_hidden'])
        self.assertTrue(resp.context['right_sidebar_hidden'])

    def test_groups_with_items_structure(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        gw = resp.context['groups_with_items']
        self.assertEqual(len(gw), 1)
        self.assertEqual(gw[0]['group'], self.group)
        self.assertIn(self.item1, gw[0]['items'])

    def test_ungrouped_items(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        ungrouped = list(resp.context['ungrouped_items'])
        self.assertIn(self.item2, ungrouped)
        self.assertNotIn(self.item1, ungrouped)

    def test_view_mode_default_list(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertEqual(resp.context['view_mode'], 'list')

    def test_view_mode_grid(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url + '?view=grid')
        self.assertEqual(resp.context['view_mode'], 'grid')

    def test_is_admin_true_for_owner(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertTrue(resp.context['is_admin'])

    def test_is_admin_false_for_viewer(self):
        # Make catalog public so other user can see it
        self.catalog.is_public = True
        self.catalog.save()
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.context['is_admin'])

    def test_public_catalog_visible_to_logged_in_non_member(self):
        self.catalog.is_public = True
        self.catalog.save()
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_browse_view --settings pipes.settings.local
```

Expected: errors like `NoReverseMatch: 'catalog_browse'` or import errors — confirms nothing exists yet.

- [ ] **Step 3: Implement the view**

Create `pipes/catalog/views/CatalogBrowseView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem
from pipes.catalog.utils import get_visible_catalogs


class CatalogBrowseView(LoginRequiredMixin, View):

    def get(self, request, pk):
        catalog = get_object_or_404(get_visible_catalogs(request.user), pk=pk)

        items_prefetch = Prefetch(
            'items',
            queryset=CatalogItem.objects.select_related('entity_version', 'entity'),
        )
        groups = list(
            CatalogGroup.objects.filter(catalog=catalog)
            .prefetch_related(items_prefetch)
            .order_by('order', 'name')
        )

        grouped_item_ids = set()
        groups_with_items = []
        for group in groups:
            items = list(group.items.all())
            for item in items:
                grouped_item_ids.add(item.pk)
            groups_with_items.append({'group': group, 'items': items})

        ungrouped_items = list(
            catalog.items.select_related('entity_version', 'entity')
            .exclude(pk__in=grouped_item_ids)
        )

        view_mode = request.GET.get('view', 'list')
        if view_mode not in ('list', 'grid'):
            view_mode = 'list'

        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, catalog, min_level=4)

        return render(request, 'catalog-browse.html', {
            'catalog': catalog,
            'groups_with_items': groups_with_items,
            'ungrouped_items': ungrouped_items,
            'is_admin': is_admin,
            'view_mode': view_mode,
            'left_sidebar_hidden': True,
            'right_sidebar_hidden': True,
        })
```

- [ ] **Step 4: Register in `__init__.py`**

Add to `pipes/catalog/views/__init__.py` (after existing imports):

```python
from .CatalogBrowseView import CatalogBrowseView
```

- [ ] **Step 5: Register URL**

In `pipes/catalog/urls.py`, add `CatalogBrowseView` to the import and add the path after `catalog_detail`:

```python
# In the import block, add:
from .views import (
    ...
    CatalogBrowseView,
)

# In urlpatterns, after catalog_detail:
path('catalogs/<int:pk>/browse/', CatalogBrowseView.as_view(), name='catalog_browse'),
```

- [ ] **Step 6: Run tests — confirm they pass**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_browse_view --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 7: Commit**

```bash
git add pipes/catalog/views/CatalogBrowseView.py pipes/catalog/views/__init__.py pipes/catalog/urls.py pipes/catalog/tests/test_catalog_browse_view.py
git commit -m "feat(catalog): add CatalogBrowseView at /catalogs/<pk>/browse/"
```

---

## Task 2: Template

**Files:**
- Create: `pipes/catalog/templates/catalog-browse.html`

**Interfaces:**
- Consumes: context from Task 1 — `catalog`, `groups_with_items`, `ungrouped_items`, `is_admin`, `view_mode`

- [ ] **Step 1: Create the template**

Create `pipes/catalog/templates/catalog-browse.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}{{ catalog.name }} | Browse | PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/catalog.css' %}">
  <link rel="stylesheet" href="{% static 'css/myproject.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'catalog_list' %}">Catalogs</a></li>
      <li class="breadcrumb-item">
        {% if is_admin %}
          <a href="{% url 'catalog_detail' catalog.pk %}">{{ catalog.name }}</a>
        {% else %}
          {{ catalog.name }}
        {% endif %}
      </li>
      <li class="breadcrumb-item active" aria-current="page">Browse</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block content %}
<div class="container-fluid px-4 my-4">

  {# Page header #}
  <div class="d-flex justify-content-between align-items-center mb-4">
    <div class="d-flex align-items-center gap-3">
      <div class="catalog-card-avatar flex-shrink-0">
        <i class="fa-solid fa-layer-group"></i>
      </div>
      <div>
        <div class="d-flex align-items-center gap-2 mb-1">
          <h4 class="mb-0 fw-semibold">{{ catalog.name }}</h4>
          {% if catalog.is_public %}
            <span class="catalog-public-badge">Public</span>
          {% else %}
            <span class="badge bg-secondary" style="font-size:0.7rem;">Private</span>
          {% endif %}
        </div>
        {% if catalog.description %}
          <p class="text-muted small mb-0">{{ catalog.description }}</p>
        {% endif %}
      </div>
    </div>
    <div class="d-flex align-items-center gap-2">
      {% if is_admin %}
      <a href="{% url 'catalog_detail' catalog.pk %}" class="btn btn-sm btn-outline-secondary">
        <i class="fa-solid fa-gear me-1 fa-sm"></i>Manage
      </a>
      {% endif %}
      <div class="btn-group btn-group-sm" role="group" aria-label="View mode">
        <a href="?view=list"
           class="btn {% if view_mode == 'list' %}btn-secondary{% else %}btn-outline-secondary{% endif %}"
           title="List view">
          <i class="fa-solid fa-list"></i>
        </a>
        <a href="?view=grid"
           class="btn {% if view_mode == 'grid' %}btn-secondary{% else %}btn-outline-secondary{% endif %}"
           title="Grid view">
          <i class="fa-solid fa-table-cells"></i>
        </a>
      </div>
    </div>
  </div>

  {% if not groups_with_items and not ungrouped_items %}
  {# Empty state #}
  <div class="catalog-empty-state">
    <i class="fa-solid fa-layer-group" style="font-size:4rem;opacity:0.2;"></i>
    <p class="fw-semibold mt-3 mb-1">This catalog has no items yet.</p>
  </div>

  {% else %}

  {% for gd in groups_with_items %}
  {% if gd.items %}
  <div class="mb-5 ps-3" style="border-left:3px solid #0079C2;">
    <h6 class="fw-semibold mb-3" style="font-size:0.95rem;">{{ gd.group.name }}</h6>

    {% if view_mode == 'list' %}
    <div class="table-responsive">
      <table class="table table-sm k-table mb-0" style="font-size:0.85rem;">
        <thead class="table-light">
          <tr>
            <th>Name</th>
            <th style="width:90px;">Kind</th>
            <th>Description</th>
          </tr>
        </thead>
        <tbody>
          {% for item in gd.items %}
          {% with meta=item.entity_version.metadata %}
          <tr>
            <td>
              <a href="{% if item.entity.kind == 'catalog_model' %}{% url 'catalog_model_detail' item.pk %}{% else %}{% url 'catalog_dataset_detail' item.pk %}{% endif %}">
                {{ meta.display_name|default:meta.name }}
              </a>
            </td>
            <td>
              <span class="badge" style="font-size:0.65rem;background-color:{% if item.entity.kind == 'catalog_model' %}#0079C2{% else %}#7DA544{% endif %};">
                {% if item.entity.kind == 'catalog_model' %}Model{% else %}Dataset{% endif %}
              </span>
            </td>
            <td class="text-muted">{{ meta.description|default:"—"|truncatechars:120 }}</td>
          </tr>
          {% endwith %}
          {% endfor %}
        </tbody>
      </table>
    </div>
    {% else %}
    <div class="catalog-card-grid">
      {% for item in gd.items %}
      {% with meta=item.entity_version.metadata %}
      <a href="{% if item.entity.kind == 'catalog_model' %}{% url 'catalog_model_detail' item.pk %}{% else %}{% url 'catalog_dataset_detail' item.pk %}{% endif %}"
         class="catalog-model-card">
        <div class="catalog-card-avatar">
          <i class="fa-solid {% if item.entity.kind == 'catalog_model' %}fa-cube{% else %}fa-database{% endif %}"></i>
        </div>
        <div>
          <div class="catalog-card-name">{{ meta.display_name|default:meta.name }}</div>
          <span class="badge mt-1" style="font-size:0.65rem;background-color:{% if item.entity.kind == 'catalog_model' %}#0079C2{% else %}#7DA544{% endif %};">
            {% if item.entity.kind == 'catalog_model' %}Model{% else %}Dataset{% endif %}
          </span>
        </div>
        {% if meta.description %}
          <div class="catalog-card-description">{{ meta.description|truncatechars:100 }}</div>
        {% endif %}
      </a>
      {% endwith %}
      {% endfor %}
    </div>
    {% endif %}
  </div>
  {% endif %}
  {% endfor %}

  {% if ungrouped_items %}
  <div class="mb-5 ps-3" style="border-left:3px solid #dee2e6;">
    <h6 class="fw-semibold mb-3 text-muted" style="font-size:0.95rem;">Other Items</h6>

    {% if view_mode == 'list' %}
    <div class="table-responsive">
      <table class="table table-sm k-table mb-0" style="font-size:0.85rem;">
        <thead class="table-light">
          <tr>
            <th>Name</th>
            <th style="width:90px;">Kind</th>
            <th>Description</th>
          </tr>
        </thead>
        <tbody>
          {% for item in ungrouped_items %}
          {% with meta=item.entity_version.metadata %}
          <tr>
            <td>
              <a href="{% if item.entity.kind == 'catalog_model' %}{% url 'catalog_model_detail' item.pk %}{% else %}{% url 'catalog_dataset_detail' item.pk %}{% endif %}">
                {{ meta.display_name|default:meta.name }}
              </a>
            </td>
            <td>
              <span class="badge" style="font-size:0.65rem;background-color:{% if item.entity.kind == 'catalog_model' %}#0079C2{% else %}#7DA544{% endif %};">
                {% if item.entity.kind == 'catalog_model' %}Model{% else %}Dataset{% endif %}
              </span>
            </td>
            <td class="text-muted">{{ meta.description|default:"—"|truncatechars:120 }}</td>
          </tr>
          {% endwith %}
          {% endfor %}
        </tbody>
      </table>
    </div>
    {% else %}
    <div class="catalog-card-grid">
      {% for item in ungrouped_items %}
      {% with meta=item.entity_version.metadata %}
      <a href="{% if item.entity.kind == 'catalog_model' %}{% url 'catalog_model_detail' item.pk %}{% else %}{% url 'catalog_dataset_detail' item.pk %}{% endif %}"
         class="catalog-model-card">
        <div class="catalog-card-avatar">
          <i class="fa-solid {% if item.entity.kind == 'catalog_model' %}fa-cube{% else %}fa-database{% endif %}"></i>
        </div>
        <div>
          <div class="catalog-card-name">{{ meta.display_name|default:meta.name }}</div>
          <span class="badge mt-1" style="font-size:0.65rem;background-color:{% if item.entity.kind == 'catalog_model' %}#0079C2{% else %}#7DA544{% endif %};">
            {% if item.entity.kind == 'catalog_model' %}Model{% else %}Dataset{% endif %}
          </span>
        </div>
        {% if meta.description %}
          <div class="catalog-card-description">{{ meta.description|truncatechars:100 }}</div>
        {% endif %}
      </a>
      {% endwith %}
      {% endfor %}
    </div>
    {% endif %}
  </div>
  {% endif %}

  {% endif %}

</div>
{% endblock content %}
```

- [ ] **Step 2: Smoke-test in browser**

Navigate to `/catalogs/<any-pk>/browse/` while logged in. Verify:
- No left or right sidebars appear
- Breadcrumb shows `Catalogs → [Name] → Browse`
- Groups render with blue left rail
- Ungrouped items appear under "Other Items" with grey left rail
- List/grid toggle works
- Item names are linked correctly
- Admin sees "Manage" button; non-admin does not

- [ ] **Step 3: Commit**

```bash
git add pipes/catalog/templates/catalog-browse.html
git commit -m "feat(catalog): add catalog-browse.html template"
```

---

## Task 3: "Browse" button on detail page

**Files:**
- Modify: `pipes/catalog/templates/catalog-detail.html`

**Interfaces:**
- Consumes: `catalog_browse` URL name from Task 1

- [ ] **Step 1: Add Browse button to detail page header**

In `pipes/catalog/templates/catalog-detail.html`, find the page header's right-side controls. Currently:

```html
    {% if is_admin %}
    <div class="dropdown">
      <button class="btn btn-sm btn-outline-secondary dropdown-toggle" type="button"
              data-bs-toggle="dropdown" aria-expanded="false">
        <i class="fa-solid fa-gear me-1 fa-sm" style="color:#0079C2;"></i>Actions
      </button>
```

Add a "Browse" button **before** the admin-gated dropdown, so all users who can see the catalog see it:

```html
    <div class="d-flex align-items-center gap-2">
      <a href="{% url 'catalog_browse' catalog.pk %}" class="btn btn-sm btn-outline-primary">
        <i class="fa-solid fa-eye me-1 fa-sm"></i>Browse
      </a>
      {% if is_admin %}
      <div class="dropdown">
        <button class="btn btn-sm btn-outline-secondary dropdown-toggle" type="button"
                data-bs-toggle="dropdown" aria-expanded="false">
          <i class="fa-solid fa-gear me-1 fa-sm" style="color:#0079C2;"></i>Actions
        </button>
        <ul class="dropdown-menu dropdown-menu-end shadow" style="min-width:200px;font-size:0.82rem;">
          <li><h6 class="dropdown-header text-uppercase" style="font-size:0.65rem;letter-spacing:0.05em;">Catalog</h6></li>
          <li>
            <a class="dropdown-item py-1 text-danger" href="#"
               data-bs-toggle="modal" data-bs-target="#catalogDeleteModal">
              <i class="fa-solid fa-trash me-2 fa-sm"></i>Delete Catalog
            </a>
          </li>
        </ul>
      </div>
      {% endif %}
    </div>
```

Note the wrapping `<div class="d-flex align-items-center gap-2">` replaces the existing bare `{% if is_admin %}` block at the header right side.

- [ ] **Step 2: Verify in browser**

Load `/catalogs/<pk>/` — confirm "Browse" button appears for both admins and non-admins. Click it — confirm it navigates to the browse page. On the browse page, confirm "Manage" is only visible to admins and links back.

- [ ] **Step 3: Run full catalog test suite**

```bash
docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local
```

Expected: all tests pass (94 existing + new browse tests).

- [ ] **Step 4: Commit**

```bash
git add pipes/catalog/templates/catalog-detail.html
git commit -m "feat(catalog): add Browse button to catalog detail page header"
```
