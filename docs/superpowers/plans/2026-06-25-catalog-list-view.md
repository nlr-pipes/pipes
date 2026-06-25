# CatalogListView Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a `CatalogListView` at `/catalog/catalogs/` that shows all visible `Catalog` objects in a list or grid layout with per-catalog stats, and wire the sidebar Catalogs link to it.

**Architecture:** One new view (`CatalogListView`) using `LoginRequiredMixin` and a new helper `get_visible_catalogs(user)` in `utils.py`. The template handles both list and grid modes via a `?view=` query param — no JS, pure server-side toggle. Each catalog is annotated in Python with `total_items` and `total_groups` after queryset materialisation.

**Tech Stack:** Django, Bootstrap 5, Font Awesome. Run tests with `docker compose exec app python manage.py test <test-paths> --settings pipes.settings.local`.

## Global Constraints

- `LoginRequiredMixin` — no anonymous access to `catalog_list`
- URL name: `catalog_list`, path: `catalog/catalogs/`
- `view_mode` default: `'list'`; `?view=grid` enables grid
- `+Catalog` button links to `#` (placeholder — detail/create views not in scope)
- Catalog name/detail links go to `#` (placeholder)
- Template name: `catalog-catalog-list.html`
- Never use `.venv` or `pyenv` — tests via `docker compose exec app python manage.py test`

---

## File Map

**Created:**
- `pipes/catalog/views/CatalogListView.py`
- `pipes/catalog/templates/catalog-catalog-list.html`
- `pipes/catalog/tests/test_catalog_list_view.py`

**Modified:**
- `pipes/catalog/utils.py` — add `get_visible_catalogs(user)`
- `pipes/catalog/views/__init__.py` — add `CatalogListView` export
- `pipes/catalog/urls.py` — add `catalog/catalogs/` route
- `pipes/catalog/templates/catalog-left-sidebar.html` — activate Catalogs link

---

### Task 1: Add `get_visible_catalogs` to utils and wire URL + view

**Files:**
- Modify: `pipes/catalog/utils.py`
- Create: `pipes/catalog/views/CatalogListView.py`
- Modify: `pipes/catalog/views/__init__.py`
- Modify: `pipes/catalog/urls.py`
- Create: `pipes/catalog/tests/test_catalog_list_view.py`

**Interfaces:**
- Produces: `get_visible_catalogs(user) -> QuerySet[Catalog]` consumed by `CatalogListView`
- Produces: `CatalogListView` at `catalog_list` URL, context keys: `catalogs` (list), `total_count` (int), `view_mode` ('list'|'grid')

- [ ] **Step 1: Write failing tests**

Create `pipes/catalog/tests/test_catalog_list_view.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog(name, is_public=False, user=None):
    return Catalog.objects.create(name=name, is_public=is_public, created_by=user)


def make_catalog_item(catalog, user=None):
    e = Entity.objects.create(family='default', kind='catalog_model', name=f'e-{catalog.name}', created_by=user)
    ev = EntityVersion.objects.create(entity=e, version=1, is_current=True, metadata={'name': e.name})
    item = CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user)
    catalog.items.add(item)
    return item


class CatalogListViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.url = reverse('catalog_list')
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_login_required(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_authenticated_user_can_access(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_sees_public_catalog(self):
        cat = make_catalog('Public', is_public=True)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        names = [c.name for c in response.context['catalogs']]
        self.assertIn('Public', names)

    def test_does_not_see_private_catalog_without_binding(self):
        make_catalog('Private', is_public=False)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        names = [c.name for c in response.context['catalogs']]
        self.assertNotIn('Private', names)

    def test_sees_private_catalog_via_user_binding(self):
        cat = make_catalog('PrivateUser', is_public=False)
        ct = ContentType.objects.get_for_model(Catalog)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=cat.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        names = [c.name for c in response.context['catalogs']]
        self.assertIn('PrivateUser', names)

    def test_sees_private_catalog_via_group_binding(self):
        cat = make_catalog('PrivateGroup', is_public=False)
        group = AccessGroup.objects.create(name='Team')
        GroupMembership.objects.create(user=self.user, group=group, role=self.admin_role)
        ct = ContentType.objects.get_for_model(Catalog)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=cat.pk)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        names = [c.name for c in response.context['catalogs']]
        self.assertIn('PrivateGroup', names)

    def test_total_items_annotated(self):
        cat = make_catalog('WithItems', is_public=True)
        make_catalog_item(cat)
        make_catalog_item(cat)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        cat_ctx = next(c for c in response.context['catalogs'] if c.name == 'WithItems')
        self.assertEqual(cat_ctx.total_items, 2)

    def test_total_groups_annotated(self):
        cat = make_catalog('WithGroups', is_public=True)
        CatalogGroup.objects.create(catalog=cat, name='G1', order=1)
        CatalogGroup.objects.create(catalog=cat, name='G2', order=2)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        cat_ctx = next(c for c in response.context['catalogs'] if c.name == 'WithGroups')
        self.assertEqual(cat_ctx.total_groups, 2)

    def test_default_view_mode_is_list(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.context['view_mode'], 'list')

    def test_grid_view_mode_from_query_param(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url + '?view=grid')
        self.assertEqual(response.context['view_mode'], 'grid')

    def test_total_count_in_context(self):
        make_catalog('C1', is_public=True)
        make_catalog('C2', is_public=True)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.context['total_count'], 2)
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_list_view --settings pipes.settings.local 2>&1 | tail -5
```

Expected: `ImportError` or `NoReverseMatch` (URL not yet defined).

- [ ] **Step 3: Add `get_visible_catalogs` to `pipes/catalog/utils.py`**

Append to the end of the existing `pipes/catalog/utils.py`:

```python
def get_visible_catalogs(user):
    """Return Catalog queryset visible to user.

    Visibility rules (OR):
      1. Catalog.is_public=True
      2. User has UserResourceBinding on the Catalog
      3. User has GroupResourceBinding via group membership on the Catalog
      4. User is superuser (sees all)
    """
    if user.is_superuser:
        return Catalog.objects.all()

    from pipes.access.models import GroupResourceBinding, UserResourceBinding

    ct = ContentType.objects.get_for_model(Catalog)

    direct_ids = UserResourceBinding.objects.filter(
        user=user,
        content_type=ct,
    ).values_list('object_id', flat=True)

    group_ids = GroupResourceBinding.objects.filter(
        content_type=ct,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)

    return Catalog.objects.filter(
        Q(is_public=True) | Q(pk__in=direct_ids) | Q(pk__in=group_ids)
    ).distinct()
```

- [ ] **Step 4: Create `pipes/catalog/views/CatalogListView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView

from pipes.catalog.utils import get_visible_catalogs


class CatalogListView(LoginRequiredMixin, TemplateView):
    template_name = "catalog-catalog-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        view_mode = self.request.GET.get('view', 'list')
        if view_mode not in ('list', 'grid'):
            view_mode = 'list'

        catalogs = list(get_visible_catalogs(user).prefetch_related('items', 'groups'))
        for cat in catalogs:
            cat.total_items = cat.items.count()
            cat.total_groups = cat.groups.count()

        context['catalogs'] = catalogs
        context['total_count'] = len(catalogs)
        context['view_mode'] = view_mode
        return context
```

- [ ] **Step 5: Add export to `pipes/catalog/views/__init__.py`**

Add at the end of the file:

```python
from .CatalogListView import CatalogListView
```

- [ ] **Step 6: Add URL to `pipes/catalog/urls.py`**

Add the import and path:

```python
from .views import (
    CatalogView,
    CatalogListView,
    CatalogModelListView,
    ...
)

urlpatterns = [
    path('catalog/', CatalogView.as_view(), name='catalog'),
    path('catalog/catalogs/', CatalogListView.as_view(), name='catalog_list'),
    ...
]
```

(Add `CatalogListView` to the existing import block and add the new path just after the `catalog/` route.)

- [ ] **Step 7: Run tests to confirm they pass**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_list_view --settings pipes.settings.local 2>&1 | tail -5
```

Expected: `Ran 11 tests ... OK`

- [ ] **Step 8: Commit**

```bash
git add pipes/catalog/utils.py pipes/catalog/views/CatalogListView.py pipes/catalog/views/__init__.py pipes/catalog/urls.py pipes/catalog/tests/test_catalog_list_view.py
git commit -m "feat: add CatalogListView with get_visible_catalogs and tests"
```

---

### Task 2: Build the template and activate the sidebar link

**Files:**
- Create: `pipes/catalog/templates/catalog-catalog-list.html`
- Modify: `pipes/catalog/templates/catalog-left-sidebar.html`

**Interfaces:**
- Consumes: `catalogs` (list of `Catalog` with `total_items`, `total_groups`), `total_count` (int), `view_mode` ('list'|'grid') from Task 1

- [ ] **Step 1: Create `pipes/catalog/templates/catalog-catalog-list.html`**

```html
{% extends "base.html" %}
{% load static %}

{% block title %}Catalogs | PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/catalog.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'catalog' %}">Catalog</a></li>
      <li class="breadcrumb-item active" aria-current="page">Catalogs</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "catalog-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid">
  <div class="m-3">

    {# Page header #}
    <div class="d-flex align-items-center justify-content-between mb-4">
      <div>
        <h1 class="h3 mb-1 fw-bold">Catalogs</h1>
        <p class="text-muted small mb-0">{{ total_count }} catalog{{ total_count|pluralize }}</p>
      </div>
      <div class="d-flex align-items-center gap-2">
        {# View toggle #}
        <div class="btn-group btn-group-sm" role="group" aria-label="View mode">
          <a href="?view=list" class="btn {% if view_mode == 'list' %}btn-secondary{% else %}btn-outline-secondary{% endif %}"
             title="List view">
            <i class="fa-solid fa-list"></i>
          </a>
          <a href="?view=grid" class="btn {% if view_mode == 'grid' %}btn-secondary{% else %}btn-outline-secondary{% endif %}"
             title="Grid view">
            <i class="fa-solid fa-table-cells"></i>
          </a>
        </div>
        {# +Catalog placeholder #}
        <a href="#" class="btn btn-sm" style="background-color:#0079C2;color:#fff;">
          <i class="fa-solid fa-plus me-1"></i>Catalog
        </a>
      </div>
    </div>

    {% if catalogs %}

      {% if view_mode == 'grid' %}
      {# Grid view #}
      <div class="catalog-card-grid">
        {% for cat in catalogs %}
        <a href="#" class="catalog-model-card">
          <div class="catalog-card-avatar">
            <i class="fa-solid fa-layer-group"></i>
          </div>
          <div>
            <div class="catalog-card-name">{{ cat.name }}</div>
            {% if cat.is_public %}
              <span class="catalog-public-badge mt-1">Public</span>
            {% else %}
              <span class="badge bg-secondary mt-1" style="font-size:0.7rem;">Private</span>
            {% endif %}
          </div>
          {% if cat.description %}
            <div class="catalog-card-description">{{ cat.description }}</div>
          {% endif %}
          <div class="text-muted" style="font-size:0.78rem;">
            <i class="fa-solid fa-cube me-1"></i>{{ cat.total_items }} item{{ cat.total_items|pluralize }}
            <span class="mx-1">&middot;</span>
            <i class="fa-solid fa-object-group me-1"></i>{{ cat.total_groups }} group{{ cat.total_groups|pluralize }}
            <span class="mx-1">&middot;</span>
            {{ cat.created_at|date:"Y-m-d" }}
          </div>
        </a>
        {% endfor %}
      </div>

      {% else %}
      {# List view (default) #}
      <div class="table-responsive">
        <table class="table k-table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Description</th>
              <th>Visibility</th>
              <th>Items</th>
              <th>Groups</th>
              <th>Created by</th>
              <th>Created</th>
            </tr>
          </thead>
          <tbody>
            {% for cat in catalogs %}
            <tr>
              <td><a href="#">{{ cat.name }}</a></td>
              <td class="text-muted">{{ cat.description|truncatechars:80|default:"—" }}</td>
              <td>
                {% if cat.is_public %}
                  <span class="catalog-public-badge">Public</span>
                {% else %}
                  <span class="badge bg-secondary" style="font-size:0.7rem;">Private</span>
                {% endif %}
              </td>
              <td>{{ cat.total_items }}</td>
              <td>{{ cat.total_groups }}</td>
              <td class="text-muted">
                {% if cat.created_by %}
                  {{ cat.created_by.get_full_name|default:cat.created_by.email }}
                {% else %}—{% endif %}
              </td>
              <td class="text-muted">{{ cat.created_at|date:"Y-m-d" }}</td>
            </tr>
            {% endfor %}
          </tbody>
        </table>
      </div>
      {% endif %}

    {% else %}
    {# Empty state #}
    <div class="text-center py-5">
      <i class="fa-solid fa-layer-group text-muted" style="font-size:4rem;opacity:0.2;"></i>
      <p class="fw-semibold mt-3 mb-1">No catalogs yet</p>
      <p class="text-muted small mb-0">Create one with <strong>+ Catalog</strong>.</p>
    </div>
    {% endif %}

  </div>
</div>
{% endblock content %}
```

- [ ] **Step 2: Activate the Catalogs link in `catalog-left-sidebar.html`**

Replace:
```html
      <a href="#" class="nav-link disabled" title="Catalogs (coming soon)" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-layer-group"></i><span class="nav-label">Catalogs</span>
      </a>
```

With:
```html
      <a href="{% url 'catalog_list' %}" class="nav-link {% if request.resolver_match.url_name == 'catalog_list' %}active{% endif %}" title="Catalogs" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-layer-group"></i><span class="nav-label">Catalogs</span>
      </a>
```

- [ ] **Step 3: Run Django check**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local 2>&1 | grep -v treebeard
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 4: Run full catalog tests**

```bash
docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local 2>&1 | tail -5
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/templates/catalog-catalog-list.html pipes/catalog/templates/catalog-left-sidebar.html
git commit -m "feat: add CatalogListView template and activate sidebar Catalogs link"
```
