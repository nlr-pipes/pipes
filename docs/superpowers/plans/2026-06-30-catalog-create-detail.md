# Catalog Create & Detail Views Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add CatalogCreateView, CatalogDetailView, and CatalogUpdateView so users can create catalogs, manage catalog groups inline, and assign existing CatalogItems to groups or ungrouped — all saved with a single button.

**Architecture:** Three new view files in `pipes/catalog/views/`, two new access-group binding views for `Catalog`-scoped RBAC, two new templates, and a URL restructure moving the catalog list to `/catalogs/`. The detail page doubles as the edit page for Admin users — no separate edit URL. Item assignments live in the DOM as hidden inputs until Save, committed in a single transaction.

**Tech Stack:** Django class-based views, Django templates, Bootstrap 5 modals, vanilla JS for item picker filtering and group DOM management, HTMX for collaborators panel (existing pattern), PostgreSQL via Django ORM.

## Global Constraints

- Run tests with: `docker compose exec app python manage.py test <test-paths> --settings pipes.settings.local`
- Never use `.venv` or pyenv-managed environments
- All new views use `LoginRequiredMixin`
- Admin check uses `user_has_role_on_object(user, catalog, min_level=4)` from `pipes.access.utils`
- Catalog visibility uses `get_visible_catalogs(user)` from `pipes.catalog.utils`
- Role badge colors: Admin=`#0079C2`, Editor=`#7DA544`, Contributor=`#00A3E4`, Viewer=`#626D72`
- Breadcrumb root for catalog section: `Catalogs` (links to `catalog_list`)
- All templates extend `base.html`, include `catalog-left-sidebar.html`, load `catalog.css` and `myproject.css`

---

## Task 1: Update URL structure

**Files:**
- Modify: `pipes/catalog/urls.py`
- Modify: `pipes/catalog/templates/catalog-left-sidebar.html` (breadcrumb `catalog_list` link — already uses `{% url 'catalog_list' %}`, no change needed since name stays same)
- Modify: `pipes/catalog/templates/catalog-list.html` (wire `+ Catalog` button)
- Test: `pipes/catalog/tests/test_catalog_list_view.py` (existing tests must still pass after URL change)

**Interfaces:**
- Produces: URL names `catalog_list` (at `/catalogs/`), `catalog_create`, `catalog_detail`, `catalog_update`, `catalog_access_group_add`, `catalog_access_group_revoke`

- [ ] **Step 1: Update `catalog/urls.py`**

Replace the file content with:

```python
from django.urls import path

from .views import (
    CatalogView,
    CatalogListView,
    CatalogCreateView,
    CatalogDetailView,
    CatalogUpdateView,
    CatalogAccessGroupAddView,
    CatalogAccessGroupRevokeView,
    CatalogModelListView,
    CatalogModelDetailView,
    CatalogModelDeleteView,
    CatalogDatasetListView,
    CatalogDatasetDetailView,
    CatalogDatasetDeleteView,
)

urlpatterns = [
    path('catalog/', CatalogView.as_view(), name='catalog'),
    path('catalogs/', CatalogListView.as_view(), name='catalog_list'),
    path('catalogs/create/', CatalogCreateView.as_view(), name='catalog_create'),
    path('catalogs/<int:pk>/', CatalogDetailView.as_view(), name='catalog_detail'),
    path('catalogs/<int:pk>/update/', CatalogUpdateView.as_view(), name='catalog_update'),
    path('catalogs/<int:pk>/access/add/', CatalogAccessGroupAddView.as_view(), name='catalog_access_group_add'),
    path('catalogs/<int:pk>/access/<int:gid>/revoke/', CatalogAccessGroupRevokeView.as_view(), name='catalog_access_group_revoke'),
    path('catalog/models/', CatalogModelListView.as_view(), name='catalog_model_list'),
    path('catalog/models/<int:pk>/', CatalogModelDetailView.as_view(), name='catalog_model_detail'),
    path('catalog/models/<int:pk>/delete/', CatalogModelDeleteView.as_view(), name='catalog_model_delete'),
    path('catalog/datasets/', CatalogDatasetListView.as_view(), name='catalog_dataset_list'),
    path('catalog/datasets/<int:pk>/', CatalogDatasetDetailView.as_view(), name='catalog_dataset_detail'),
    path('catalog/datasets/<int:pk>/delete/', CatalogDatasetDeleteView.as_view(), name='catalog_dataset_delete'),
]
```

- [ ] **Step 2: Add stub imports to `pipes/catalog/views/__init__.py`**

Add these stubs so the URL conf doesn't crash before the real views exist (we'll replace them in later tasks):

```python
from .CatalogView import CatalogView
from .CatalogListView import CatalogListView
from .CatalogModelListView import CatalogModelListView
from .CatalogModelDetailView import CatalogModelDetailView
from .CatalogModelDeleteView import CatalogModelDeleteView
from .CatalogDatasetListView import CatalogDatasetListView
from .CatalogDatasetDetailView import CatalogDatasetDetailView
from .CatalogDatasetDeleteView import CatalogDatasetDeleteView

# Stubs — implemented in later tasks
class CatalogCreateView:
    pass
class CatalogDetailView:
    pass
class CatalogUpdateView:
    pass
class CatalogAccessGroupAddView:
    pass
class CatalogAccessGroupRevokeView:
    pass
```

- [ ] **Step 3: Wire the `+ Catalog` button in `catalog-list.html`**

Find this line in `pipes/catalog/templates/catalog-list.html`:
```html
        <a href="#" class="btn btn-sm" style="background-color:#0079C2;color:#fff;">
          <i class="fa-solid fa-plus me-1"></i>Catalog
        </a>
```
Replace `href="#"` with `href="{% url 'catalog_create' %}"`.

Also update the empty-state link (if present):
```html
      <p class="text-muted small mb-0">Create one with <strong>+ Catalog</strong>.</p>
```
Change to:
```html
      <p class="text-muted small mb-0"><a href="{% url 'catalog_create' %}">+ Catalog</a> to get started.</p>
```

Also update list/grid row catalog name links from `href="#"` to `href="{% url 'catalog_detail' cat.pk %}"` in both grid and list sections.

- [ ] **Step 4: Run existing catalog list tests to verify URL rename didn't break them**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_list_view --settings pipes.settings.local
```
Expected: All tests pass (the URL name `catalog_list` is unchanged — only the path changed from `/catalog/catalogs/` to `/catalogs/`).

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/urls.py pipes/catalog/views/__init__.py pipes/catalog/templates/catalog-list.html
git commit -m "feat(catalog): restructure URLs, add stubs for create/detail/update views"
```

---

## Task 2: CatalogCreateView

**Files:**
- Create: `pipes/catalog/views/CatalogCreateView.py`
- Create: `pipes/catalog/templates/catalog-create.html`
- Modify: `pipes/catalog/views/__init__.py` (replace stub)
- Create: `pipes/catalog/tests/test_catalog_create_view.py`

**Interfaces:**
- Consumes: `Catalog` model, `UserResourceBinding`, `AccessRole` from `pipes.access.models`, `get_visible_catalogs` from `pipes.catalog.utils`
- Produces: `CatalogCreateView` — GET renders form, POST creates `Catalog` + `UserResourceBinding(Admin)` + redirects to `catalog_detail/<pk>/`

- [ ] **Step 1: Write the failing tests**

Create `pipes/catalog/tests/test_catalog_create_view.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class CatalogCreateViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='creator', password='pass')
        self.url = reverse('catalog_create')

    def test_login_required(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_get_renders_form(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'New Catalog')

    def test_post_creates_catalog(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {
            'name': 'My Catalog',
            'description': 'A test catalog',
            'is_public': '',
        })
        self.assertEqual(Catalog.objects.filter(name='My Catalog').count(), 1)

    def test_post_creates_admin_binding(self):
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Bound Catalog', 'description': ''})
        catalog = Catalog.objects.get(name='Bound Catalog')
        ct = ContentType.objects.get_for_model(Catalog)
        binding = UserResourceBinding.objects.filter(
            user=self.user, content_type=ct, object_id=catalog.pk
        ).select_related('role').first()
        self.assertIsNotNone(binding)
        self.assertEqual(binding.role.level, 4)

    def test_post_redirects_to_detail(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {'name': 'Redirect Catalog', 'description': ''})
        catalog = Catalog.objects.get(name='Redirect Catalog')
        self.assertRedirects(response, reverse('catalog_detail', args=[catalog.pk]))

    def test_post_missing_name_shows_error(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {'name': '', 'description': ''})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'required')

    def test_is_public_checkbox(self):
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Public Cat', 'description': '', 'is_public': 'on'})
        catalog = Catalog.objects.get(name='Public Cat')
        self.assertTrue(catalog.is_public)
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_create_view --settings pipes.settings.local
```
Expected: FAIL — `CatalogCreateView` is a stub `pass` class.

- [ ] **Step 3: Implement `CatalogCreateView`**

Create `pipes/catalog/views/CatalogCreateView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views import View

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog


class CatalogCreateView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        return render(request, 'catalog-create.html', {})

    def post(self, request, *args, **kwargs):
        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        is_public = request.POST.get('is_public') == 'on'

        errors = {}
        if not name:
            errors['name'] = 'Name is required.'

        if errors:
            return render(request, 'catalog-create.html', {'errors': errors, 'post': request.POST})

        catalog = Catalog.objects.create(
            name=name,
            description=description,
            is_public=is_public,
            created_by=request.user,
        )

        admin_role = AccessRole.objects.filter(level=4).order_by('level').first()
        if admin_role:
            ct = ContentType.objects.get_for_model(Catalog)
            UserResourceBinding.objects.get_or_create(
                user=request.user,
                content_type=ct,
                object_id=catalog.pk,
                defaults={'role': admin_role},
            )

        return redirect(reverse('catalog_detail', args=[catalog.pk]))
```

- [ ] **Step 4: Create `catalog-create.html`**

Create `pipes/catalog/templates/catalog-create.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}New Catalog | PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/catalog.css' %}">
  <link rel="stylesheet" href="{% static 'css/myproject.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'catalog_list' %}">Catalogs</a></li>
      <li class="breadcrumb-item active" aria-current="page">New Catalog</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "catalog-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">
  <div class="row justify-content-center">
    <div class="col-lg-7">
      <div class="card border-0 shadow-sm">
        <div class="card-header border-bottom bg-transparent">
          <h5 class="mb-0 fw-semibold"><i class="fa-solid fa-layer-group me-2" style="color:#0079C2;"></i>New Catalog</h5>
        </div>
        <div class="card-body">
          <form method="post">
            {% csrf_token %}
            <div class="mb-3">
              <label for="id_name" class="form-label fw-medium">Name <span class="text-danger">*</span></label>
              <input type="text" class="form-control{% if errors.name %} is-invalid{% endif %}"
                     id="id_name" name="name"
                     value="{{ post.name|default:'' }}" required maxlength="256" />
              {% if errors.name %}<div class="invalid-feedback">{{ errors.name }}</div>{% endif %}
            </div>
            <div class="mb-3">
              <label for="id_description" class="form-label fw-medium">Description</label>
              <textarea class="form-control" id="id_description" name="description"
                        rows="3">{{ post.description|default:'' }}</textarea>
            </div>
            <div class="mb-4">
              <div class="form-check">
                <input class="form-check-input" type="checkbox" id="id_is_public" name="is_public"
                       {% if post.is_public %}checked{% endif %} />
                <label class="form-check-label" for="id_is_public">
                  Public <span class="text-muted small">(visible to all users)</span>
                </label>
              </div>
            </div>
            <div class="d-flex gap-2">
              <button type="submit" class="btn btn-sm" style="background-color:#0079C2;color:#fff;">
                Create Catalog
              </button>
              <a href="{% url 'catalog_list' %}" class="btn btn-sm btn-outline-secondary">Cancel</a>
            </div>
          </form>
        </div>
      </div>
    </div>
  </div>
</div>
{% endblock content %}
```

- [ ] **Step 5: Replace stub in `views/__init__.py`**

Replace:
```python
class CatalogCreateView:
    pass
```
With:
```python
from .CatalogCreateView import CatalogCreateView
```

- [ ] **Step 6: Run tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_create_view --settings pipes.settings.local
```
Expected: All 7 tests pass.

- [ ] **Step 7: Commit**

```bash
git add pipes/catalog/views/CatalogCreateView.py pipes/catalog/views/__init__.py pipes/catalog/templates/catalog-create.html pipes/catalog/tests/test_catalog_create_view.py
git commit -m "feat(catalog): add CatalogCreateView with admin binding on create"
```

---

## Task 3: CatalogAccessGroupAddView and CatalogAccessGroupRevokeView

**Files:**
- Create: `pipes/catalog/views/CatalogAccessGroupAddView.py`
- Create: `pipes/catalog/views/CatalogAccessGroupRevokeView.py`
- Modify: `pipes/catalog/views/__init__.py` (replace stubs)
- Create: `pipes/catalog/tests/test_catalog_access_group_views.py`

**Interfaces:**
- Consumes: `Catalog` model, `get_visible_catalogs`, `user_has_role_on_object`, `render_collaborators_partial`, `last_admin_check` from `pipes.access.utils`, `GroupResourceBinding`, `AccessGroup` from `pipes.access.models`
- Produces:
  - `CatalogAccessGroupAddView` — `POST /catalogs/<pk>/access/add/` — requires Admin on catalog; adds `GroupResourceBinding(group, Catalog, pk)`; returns collaborators partial HTML
  - `CatalogAccessGroupRevokeView` — `POST /catalogs/<pk>/access/<gid>/revoke/` — requires Admin; checks last-admin guard; deletes binding; returns collaborators partial HTML

- [ ] **Step 1: Write failing tests**

Create `pipes/catalog/tests/test_catalog_access_group_views.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding,
)
from pipes.catalog.models import Catalog


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog(name, user=None):
    return Catalog.objects.create(name=name, created_by=user)


def bind_user_as_admin(user, catalog):
    admin_role = make_role('Admin', 4)
    ct = ContentType.objects.get_for_model(Catalog)
    UserResourceBinding.objects.get_or_create(
        user=user, content_type=ct, object_id=catalog.pk,
        defaults={'role': admin_role},
    )


class CatalogAccessGroupAddViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='admin', password='pass')
        self.other = User.objects.create_user(username='other', password='pass')
        self.catalog = make_catalog('Cat', user=self.user)
        bind_user_as_admin(self.user, self.catalog)
        self.group = AccessGroup.objects.create(name='TeamA')
        self.url = reverse('catalog_access_group_add', args=[self.catalog.pk])

    def test_requires_login(self):
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 302)

    def test_non_admin_gets_403(self):
        self.client.force_login(self.other)
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 403)

    def test_admin_can_add_group(self):
        self.client.force_login(self.user)
        self.client.post(self.url, {'group_id': self.group.pk})
        ct = ContentType.objects.get_for_model(Catalog)
        self.assertTrue(
            GroupResourceBinding.objects.filter(
                group=self.group, content_type=ct, object_id=self.catalog.pk
            ).exists()
        )

    def test_missing_group_id_returns_error(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'select a group')

    def test_duplicate_binding_returns_error(self):
        ct = ContentType.objects.get_for_model(Catalog)
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.catalog.pk
        )
        self.client.force_login(self.user)
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertContains(response, 'already has access')


class CatalogAccessGroupRevokeViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='admin2', password='pass')
        self.catalog = make_catalog('Cat2', user=self.user)
        bind_user_as_admin(self.user, self.catalog)
        self.group = AccessGroup.objects.create(name='TeamB')
        ct = ContentType.objects.get_for_model(Catalog)
        self.binding = GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.catalog.pk
        )
        self.url = reverse('catalog_access_group_revoke', args=[self.catalog.pk, self.group.pk])

    def test_requires_login(self):
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 302)

    def test_admin_can_revoke(self):
        self.client.force_login(self.user)
        self.client.post(self.url)
        ct = ContentType.objects.get_for_model(Catalog)
        self.assertFalse(
            GroupResourceBinding.objects.filter(
                group=self.group, content_type=ct, object_id=self.catalog.pk
            ).exists()
        )
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_access_group_views --settings pipes.settings.local
```
Expected: FAIL — stubs are `pass` classes.

- [ ] **Step 3: Implement `CatalogAccessGroupAddView`**

Create `pipes/catalog/views/CatalogAccessGroupAddView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import AccessGroup, GroupResourceBinding
from pipes.access.utils import render_collaborators_partial, user_has_role_on_object
from pipes.catalog.models import Catalog

_ADD_URL = 'catalog_access_group_add'
_REVOKE_URL = 'catalog_access_group_revoke'


class CatalogAccessGroupAddView(LoginRequiredMixin, View):

    def post(self, request, pk):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not user_has_role_on_object(request.user, catalog, min_level=4):
            return HttpResponseForbidden()

        group_id = request.POST.get('group_id')
        if not group_id:
            return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL, error='Please select a group.')
        group = get_object_or_404(AccessGroup, pk=group_id)

        ct = ContentType.objects.get_for_model(Catalog)
        _, created = GroupResourceBinding.objects.get_or_create(
            group=group, content_type=ct, object_id=catalog.pk,
        )
        if not created:
            error = f'"{group.name}" already has access to this catalog.'
            return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL, error=error)

        return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL)
```

- [ ] **Step 4: Implement `CatalogAccessGroupRevokeView`**

Create `pipes/catalog/views/CatalogAccessGroupRevokeView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import GroupResourceBinding
from pipes.access.utils import last_admin_check, render_collaborators_partial, user_has_role_on_object
from pipes.catalog.models import Catalog

_ADD_URL = 'catalog_access_group_add'
_REVOKE_URL = 'catalog_access_group_revoke'


class CatalogAccessGroupRevokeView(LoginRequiredMixin, View):

    def post(self, request, pk, gid):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not user_has_role_on_object(request.user, catalog, min_level=4):
            return HttpResponseForbidden()

        ct = ContentType.objects.get_for_model(Catalog)
        binding = GroupResourceBinding.objects.filter(
            group_id=gid, content_type=ct, object_id=catalog.pk
        ).first()

        if binding is None:
            return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL)

        if not last_admin_check(catalog, exclude_grb_pk=binding.pk):
            error = 'Cannot revoke: at least one Admin must remain on this catalog.'
            return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL, error=error)

        binding.delete()
        return render_collaborators_partial(request, catalog, _ADD_URL, _REVOKE_URL)
```

- [ ] **Step 5: Replace stubs in `views/__init__.py`**

Replace:
```python
class CatalogAccessGroupAddView:
    pass
class CatalogAccessGroupRevokeView:
    pass
```
With:
```python
from .CatalogAccessGroupAddView import CatalogAccessGroupAddView
from .CatalogAccessGroupRevokeView import CatalogAccessGroupRevokeView
```

- [ ] **Step 6: Run tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_access_group_views --settings pipes.settings.local
```
Expected: All tests pass.

- [ ] **Step 7: Commit**

```bash
git add pipes/catalog/views/CatalogAccessGroupAddView.py pipes/catalog/views/CatalogAccessGroupRevokeView.py pipes/catalog/views/__init__.py pipes/catalog/tests/test_catalog_access_group_views.py
git commit -m "feat(catalog): add CatalogAccessGroupAddView and RevokeView for catalog RBAC"
```

---

## Task 4: CatalogDetailView

**Files:**
- Create: `pipes/catalog/views/CatalogDetailView.py`
- Modify: `pipes/catalog/views/__init__.py` (replace stub)
- Create: `pipes/catalog/tests/test_catalog_detail_view.py`

**Interfaces:**
- Consumes: `Catalog`, `CatalogGroup`, `CatalogItem` models; `get_visible_catalogs`, `get_visible_catalog_items` from `pipes.catalog.utils`; `user_has_role_on_object`, `collaborators_context` from `pipes.access.utils`
- Produces: `CatalogDetailView` — GET only; context keys: `catalog`, `is_admin`, `groups_with_items`, `ungrouped_items`, `all_visible_items`, plus all keys from `collaborators_context()`

- [ ] **Step 1: Write failing tests**

Create `pipes/catalog/tests/test_catalog_detail_view.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog(name, is_public=False, user=None):
    return Catalog.objects.create(name=name, is_public=is_public, created_by=user)


def bind_user_as_admin(user, catalog):
    admin_role = make_role('Admin', 4)
    ct = ContentType.objects.get_for_model(Catalog)
    UserResourceBinding.objects.get_or_create(
        user=user, content_type=ct, object_id=catalog.pk,
        defaults={'role': admin_role},
    )


def make_catalog_item(name, kind='catalog_model', user=None):
    e = Entity.objects.create(family='default', kind=kind, name=name, created_by=user)
    ev = EntityVersion.objects.create(entity=e, version=1, is_current=True, metadata={'name': name})
    return CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user)


class CatalogDetailViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='owner', password='pass')
        self.other = User.objects.create_user(username='stranger', password='pass')
        self.catalog = make_catalog('MyCatalog', is_public=False, user=self.user)
        bind_user_as_admin(self.user, self.catalog)
        self.url = reverse('catalog_detail', args=[self.catalog.pk])

    def test_login_required(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_owner_can_access(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_unauthorized_user_gets_404(self):
        self.client.force_login(self.other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 404)

    def test_public_catalog_visible_to_any_user(self):
        pub = make_catalog('PubCat', is_public=True)
        url = reverse('catalog_detail', args=[pub.pk])
        self.client.force_login(self.other)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_is_admin_true_for_owner(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertTrue(response.context['is_admin'])

    def test_is_admin_false_for_other(self):
        pub = make_catalog('PubCat2', is_public=True)
        url = reverse('catalog_detail', args=[pub.pk])
        self.client.force_login(self.other)
        response = self.client.get(url)
        self.assertFalse(response.context['is_admin'])

    def test_groups_with_items_in_context(self):
        item = make_catalog_item('ModelA', user=self.user)
        self.catalog.items.add(item)
        group = CatalogGroup.objects.create(catalog=self.catalog, name='GroupA', order=1)
        group.items.add(item)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        gwi = response.context['groups_with_items']
        self.assertEqual(len(gwi), 1)
        self.assertEqual(gwi[0]['group'], group)
        self.assertIn(item, gwi[0]['items'])

    def test_ungrouped_items_in_context(self):
        item = make_catalog_item('ModelB', user=self.user)
        self.catalog.items.add(item)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertIn(item, response.context['ungrouped_items'])

    def test_all_visible_items_in_context(self):
        item = make_catalog_item('ModelC', user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=item.entity.pk,
            role=self.admin_role,
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertIn(item, response.context['all_visible_items'])
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_detail_view --settings pipes.settings.local
```
Expected: FAIL — stub class.

- [ ] **Step 3: Implement `CatalogDetailView`**

Create `pipes/catalog/views/CatalogDetailView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import collaborators_context, user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogGroup
from pipes.catalog.utils import get_visible_catalog_items, get_visible_catalogs


class CatalogDetailView(LoginRequiredMixin, View):

    def get(self, request, pk, *args, **kwargs):
        catalog = get_object_or_404(get_visible_catalogs(request.user), pk=pk)

        groups = list(
            CatalogGroup.objects.filter(catalog=catalog)
            .prefetch_related('items__entity_version')
            .order_by('order', 'name')
        )

        grouped_item_ids = set()
        groups_with_items = []
        for group in groups:
            items = list(group.items.select_related('entity_version', 'entity').all())
            for item in items:
                grouped_item_ids.add(item.pk)
            groups_with_items.append({'group': group, 'items': items})

        ungrouped_items = list(
            catalog.items.select_related('entity_version', 'entity')
            .exclude(pk__in=grouped_item_ids)
        )

        all_visible_items = list(
            (
                get_visible_catalog_items(request.user, 'catalog_model') |
                get_visible_catalog_items(request.user, 'catalog_dataset')
            ).select_related('entity_version', 'entity').distinct()
        )

        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, catalog, min_level=4)

        ctx = {
            'catalog': catalog,
            'is_admin': is_admin,
            'groups_with_items': groups_with_items,
            'ungrouped_items': ungrouped_items,
            'all_visible_items': all_visible_items,
        }
        ctx.update(collaborators_context(
            request, catalog,
            add_url_name='catalog_access_group_add',
            revoke_url_name='catalog_access_group_revoke',
        ))
        return render(request, 'catalog-detail.html', ctx)
```

- [ ] **Step 4: Replace stub in `views/__init__.py`**

Replace:
```python
class CatalogDetailView:
    pass
```
With:
```python
from .CatalogDetailView import CatalogDetailView
```

- [ ] **Step 5: Run tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_detail_view --settings pipes.settings.local
```
Expected: All tests pass.

- [ ] **Step 6: Commit**

```bash
git add pipes/catalog/views/CatalogDetailView.py pipes/catalog/views/__init__.py pipes/catalog/tests/test_catalog_detail_view.py
git commit -m "feat(catalog): add CatalogDetailView"
```

---

## Task 5: CatalogUpdateView

**Files:**
- Create: `pipes/catalog/views/CatalogUpdateView.py`
- Modify: `pipes/catalog/views/__init__.py` (replace stub)
- Create: `pipes/catalog/tests/test_catalog_update_view.py`

**Interfaces:**
- Consumes: `Catalog`, `CatalogGroup`, `CatalogItem` models; `user_has_role_on_object` from `pipes.access.utils`; `get_visible_catalogs` from `pipes.catalog.utils`
- Produces: `CatalogUpdateView` — POST only; updates catalog metadata, groups, and item M2M assignments in one transaction; redirects to `catalog_detail/<pk>/` on success; 403 if not Admin

**POST field parsing rules:**
- `name` — required string
- `description` — optional string
- `is_public` — `'on'` means True, absent means False
- `group_ids` — list of existing group PKs to keep (multi-value: `request.POST.getlist('group_ids')`)
- `group_names` — list of new names for kept groups, parallel to `group_ids` by index
- `new_group_names` — list of names for newly added groups (multi-value)
- `group_{id}_items` — item PKs for existing group with that id (multi-value)
- `new_group_{idx}_items` — item PKs for new group at that index (multi-value)
- `ungrouped_items` — item PKs for ungrouped section (multi-value)

- [ ] **Step 1: Write failing tests**

Create `pipes/catalog/tests/test_catalog_update_view.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog(name, user=None):
    return Catalog.objects.create(name=name, created_by=user)


def bind_user_as_admin(user, catalog):
    admin_role = make_role('Admin', 4)
    ct = ContentType.objects.get_for_model(Catalog)
    UserResourceBinding.objects.get_or_create(
        user=user, content_type=ct, object_id=catalog.pk,
        defaults={'role': admin_role},
    )


def make_item(name, kind='catalog_model'):
    e = Entity.objects.create(family='default', kind=kind, name=name)
    ev = EntityVersion.objects.create(entity=e, version=1, is_current=True, metadata={'name': name})
    return CatalogItem.objects.create(entity=e, entity_version=ev)


class CatalogUpdateViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='admin', password='pass')
        self.other = User.objects.create_user(username='viewer', password='pass')
        self.catalog = make_catalog('Cat', user=self.user)
        bind_user_as_admin(self.user, self.catalog)
        self.url = reverse('catalog_update', args=[self.catalog.pk])

    def test_login_required(self):
        response = self.client.post(self.url, {'name': 'X'})
        self.assertEqual(response.status_code, 302)

    def test_non_admin_gets_403(self):
        self.client.force_login(self.other)
        response = self.client.post(self.url, {'name': 'X'})
        self.assertEqual(response.status_code, 403)

    def test_updates_name_and_description(self):
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Updated', 'description': 'Desc'})
        self.catalog.refresh_from_db()
        self.assertEqual(self.catalog.name, 'Updated')
        self.assertEqual(self.catalog.description, 'Desc')

    def test_updates_is_public(self):
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Cat', 'is_public': 'on'})
        self.catalog.refresh_from_db()
        self.assertTrue(self.catalog.is_public)

    def test_creates_new_group(self):
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Cat', 'new_group_names': ['NewGroup']})
        self.assertTrue(CatalogGroup.objects.filter(catalog=self.catalog, name='NewGroup').exists())

    def test_renames_existing_group(self):
        group = CatalogGroup.objects.create(catalog=self.catalog, name='OldName', order=1)
        self.client.force_login(self.user)
        self.client.post(self.url, {
            'name': 'Cat',
            'group_ids': [str(group.pk)],
            'group_names': ['NewName'],
        })
        group.refresh_from_db()
        self.assertEqual(group.name, 'NewName')

    def test_deletes_group_not_in_group_ids(self):
        group = CatalogGroup.objects.create(catalog=self.catalog, name='ToDelete', order=1)
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Cat'})
        self.assertFalse(CatalogGroup.objects.filter(pk=group.pk).exists())

    def test_assigns_items_to_group(self):
        item = make_item('ModelA')
        self.catalog.items.add(item)
        group = CatalogGroup.objects.create(catalog=self.catalog, name='G', order=1)
        self.client.force_login(self.user)
        self.client.post(self.url, {
            'name': 'Cat',
            'group_ids': [str(group.pk)],
            'group_names': ['G'],
            f'group_{group.pk}_items': [str(item.pk)],
        })
        self.assertIn(item, group.items.all())

    def test_ungrouped_items_added_to_catalog_items(self):
        item = make_item('ModelB')
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Cat', 'ungrouped_items': [str(item.pk)]})
        self.assertIn(item, self.catalog.items.all())

    def test_redirects_to_detail_on_success(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {'name': 'Cat'})
        self.assertRedirects(response, reverse('catalog_detail', args=[self.catalog.pk]))

    def test_deleted_group_items_move_to_ungrouped(self):
        item = make_item('ModelC')
        self.catalog.items.add(item)
        group = CatalogGroup.objects.create(catalog=self.catalog, name='G2', order=1)
        group.items.add(item)
        # Post without group_ids — group is deleted, item stays in catalog
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Cat'})
        self.assertFalse(CatalogGroup.objects.filter(pk=group.pk).exists())
        self.assertIn(item, self.catalog.items.all())
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_update_view --settings pipes.settings.local
```
Expected: FAIL.

- [ ] **Step 3: Implement `CatalogUpdateView`**

Create `pipes/catalog/views/CatalogUpdateView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages import success
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem
from pipes.catalog.utils import get_visible_catalogs


class CatalogUpdateView(LoginRequiredMixin, View):

    def post(self, request, pk, *args, **kwargs):
        catalog = get_object_or_404(get_visible_catalogs(request.user), pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=4):
            raise PermissionDenied

        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        is_public = request.POST.get('is_public') == 'on'

        # Kept existing group PKs and their new names
        kept_group_ids = request.POST.getlist('group_ids')
        kept_group_names = request.POST.getlist('group_names')
        new_group_names = request.POST.getlist('new_group_names')

        with transaction.atomic():
            # Update catalog metadata
            if name:
                catalog.name = name
            catalog.description = description
            catalog.is_public = is_public
            catalog.save()

            # Delete groups not in kept_group_ids; their items stay in catalog.items
            existing_groups = list(CatalogGroup.objects.filter(catalog=catalog))
            kept_ids_set = set(int(i) for i in kept_group_ids if i.isdigit())
            for group in existing_groups:
                if group.pk not in kept_ids_set:
                    group.delete()

            # Rename kept groups and reconcile their items
            surviving_groups = list(CatalogGroup.objects.filter(catalog=catalog))
            group_by_id = {g.pk: g for g in surviving_groups}
            for idx, gid in enumerate(kept_group_ids):
                if not gid.isdigit():
                    continue
                group = group_by_id.get(int(gid))
                if group is None:
                    continue
                if idx < len(kept_group_names):
                    new_name = kept_group_names[idx].strip()
                    if new_name:
                        group.name = new_name
                        group.save()
                item_pks = request.POST.getlist(f'group_{gid}_items')
                items = list(CatalogItem.objects.filter(pk__in=[p for p in item_pks if p.isdigit()]))
                group.items.set(items)

            # Create new groups and assign their items
            max_order = max((g.order for g in surviving_groups), default=0)
            for idx, new_name in enumerate(new_group_names):
                new_name = new_name.strip()
                if not new_name:
                    continue
                max_order += 1
                new_group = CatalogGroup.objects.create(
                    catalog=catalog, name=new_name, order=max_order,
                )
                item_pks = request.POST.getlist(f'new_group_{idx}_items')
                items = list(CatalogItem.objects.filter(pk__in=[p for p in item_pks if p.isdigit()]))
                new_group.items.set(items)

            # Reconcile catalog.items: union of all group items + ungrouped items
            ungrouped_pks = request.POST.getlist('ungrouped_items')
            ungrouped_items = list(CatalogItem.objects.filter(pk__in=[p for p in ungrouped_pks if p.isdigit()]))
            all_groups = list(CatalogGroup.objects.filter(catalog=catalog).prefetch_related('items'))
            all_item_ids = set(i.pk for g in all_groups for i in g.items.all())
            all_item_ids.update(i.pk for i in ungrouped_items)
            catalog.items.set(list(CatalogItem.objects.filter(pk__in=all_item_ids)))

        success(request, f'Catalog "{catalog.name}" updated successfully.')
        return redirect(reverse('catalog_detail', args=[catalog.pk]))
```

- [ ] **Step 4: Replace stub in `views/__init__.py`**

Replace:
```python
class CatalogUpdateView:
    pass
```
With:
```python
from .CatalogUpdateView import CatalogUpdateView
```

- [ ] **Step 5: Run tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_update_view --settings pipes.settings.local
```
Expected: All tests pass.

- [ ] **Step 6: Commit**

```bash
git add pipes/catalog/views/CatalogUpdateView.py pipes/catalog/views/__init__.py pipes/catalog/tests/test_catalog_update_view.py
git commit -m "feat(catalog): add CatalogUpdateView with full group/item reconciliation"
```

---

## Task 6: catalog-detail.html template

**Files:**
- Create: `pipes/catalog/templates/catalog-detail.html`

**Interfaces:**
- Consumes context keys: `catalog`, `is_admin`, `groups_with_items` (list of `{group, items[]}`), `ungrouped_items` (list of `CatalogItem`), `all_visible_items` (list of `CatalogItem`), `collaborator_rows`, `group_bindings`, `user_groups`, `is_admin`, `add_url`, `revoke_url_name`, `resource`
- Item picker: Bootstrap modal per group + ungrouped section; client-side JS text search over item names; multi-select checkboxes; on confirm, adds hidden inputs and visible item rows to the form

- [ ] **Step 1: Create `catalog-detail.html`**

Create `pipes/catalog/templates/catalog-detail.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}{{ catalog.name }} | Catalogs | PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/catalog.css' %}">
  <link rel="stylesheet" href="{% static 'css/myproject.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'catalog_list' %}">Catalogs</a></li>
      <li class="breadcrumb-item active" aria-current="page">Catalog[{{ catalog.pk }}]</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "catalog-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  {# Page header #}
  <div class="d-flex justify-content-between align-items-start mb-4">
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
    {% if is_admin %}
    <div class="dropdown">
      <button class="btn btn-sm btn-outline-secondary dropdown-toggle" type="button"
              data-bs-toggle="dropdown" aria-expanded="false">
        <i class="fa-solid fa-gear me-1 fa-sm" style="color:#0079C2;"></i>Actions
      </button>
      <ul class="dropdown-menu dropdown-menu-end shadow" style="min-width:180px;font-size:0.82rem;">
        <li>
          <a class="dropdown-item py-1" href="#groups-items-card">
            <i class="fa-solid fa-pen me-2 fa-sm"></i>Edit Groups & Items
          </a>
        </li>
        <li><hr class="dropdown-divider my-1"></li>
        <li><h6 class="dropdown-header text-uppercase text-danger" style="font-size:0.65rem;letter-spacing:0.05em;">Danger Zone</h6></li>
        <li>
          <a class="dropdown-item text-danger py-1" href="#"
             data-bs-toggle="modal" data-bs-target="#deleteModal">
            <i class="fa-solid fa-trash me-2 fa-sm"></i>Delete Catalog
          </a>
        </li>
      </ul>
    </div>
    {% endif %}
  </div>

  <div class="row g-4">

    {# Left column #}
    <div class="col-lg-8">

      {# Catalog Info #}
      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header border-bottom" style="background-color:#e8f4fb;">
          <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-circle-info me-2" style="color:#0079C2;"></i>Catalog Info</h6>
        </div>
        <div class="card-body p-0">
          <table class="table table-bordered mb-0 k-detail-table">
            <colgroup><col style="width:160px"><col></colgroup>
            <tr><td class="text-muted">Name</td><td>{{ catalog.name }}</td></tr>
            <tr><td class="text-muted">Description</td><td>{{ catalog.description|default:"—" }}</td></tr>
            <tr><td class="text-muted">Visibility</td><td>{% if catalog.is_public %}<span class="catalog-public-badge">Public</span>{% else %}<span class="badge bg-secondary" style="font-size:0.7rem;">Private</span>{% endif %}</td></tr>
          </table>
        </div>
      </div>

      {# Groups & Items #}
      <div class="card border-0 shadow-sm mb-4" id="groups-items-card">
        <div class="card-header border-bottom" style="background-color:#e8f4fb;">
          <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-object-group me-2" style="color:#0079C2;"></i>Groups &amp; Items</h6>
        </div>
        <div class="card-body">

          {% if is_admin %}
          <form method="post" action="{% url 'catalog_update' catalog.pk %}" id="catalog-edit-form">
            {% csrf_token %}
            <input type="hidden" name="name" value="{{ catalog.name }}">
            <input type="hidden" name="description" value="{{ catalog.description }}">
            {% if catalog.is_public %}<input type="hidden" name="is_public" value="on">{% endif %}

            {# Existing groups #}
            <div id="groups-container">
              {% for gd in groups_with_items %}
              <div class="group-section border rounded p-3 mb-3" data-group-id="{{ gd.group.pk }}">
                <input type="hidden" name="group_ids" value="{{ gd.group.pk }}">
                <div class="d-flex align-items-center justify-content-between mb-2">
                  <input type="text" class="form-control form-control-sm fw-semibold"
                         name="group_names" value="{{ gd.group.name }}"
                         style="max-width:300px;" placeholder="Group name" />
                  <button type="button" class="btn btn-sm btn-outline-danger ms-2 remove-group-btn"
                          data-group-id="{{ gd.group.pk }}"
                          title="Remove group (items stay in catalog)">
                    <i class="fa-solid fa-xmark fa-sm"></i> Remove Group
                  </button>
                </div>
                <div class="group-items-list mb-2" id="group-items-{{ gd.group.pk }}">
                  {% for item in gd.items %}
                  <div class="d-flex align-items-center justify-content-between py-1 border-bottom item-row" data-item-pk="{{ item.pk }}">
                    <span class="small">
                      <i class="fa-solid {% if item.entity.kind == 'catalog_model' %}fa-cube{% else %}fa-database{% endif %} me-1 text-muted fa-sm"></i>
                      {{ item.entity_version.metadata.display_name|default:item.entity_version.metadata.name|default:item.entity.name }}
                    </span>
                    <input type="hidden" name="group_{{ gd.group.pk }}_items" value="{{ item.pk }}">
                    <button type="button" class="btn btn-sm btn-link text-danger p-0 remove-item-btn" title="Remove from group">
                      <i class="fa-solid fa-xmark fa-sm"></i>
                    </button>
                  </div>
                  {% endfor %}
                </div>
                <button type="button" class="btn btn-sm btn-outline-secondary add-items-btn"
                        data-target="group_{{ gd.group.pk }}_items"
                        data-group-label="{{ gd.group.name }}"
                        data-modal-id="picker-modal-group-{{ gd.group.pk }}">
                  <i class="fa-solid fa-plus me-1"></i>Add Items
                </button>
              </div>
              {% endfor %}
            </div>

            {# Ungrouped items #}
            <div class="border rounded p-3 mb-3 bg-light">
              <p class="mb-2 fw-semibold small text-muted">Ungrouped Items</p>
              <div class="group-items-list mb-2" id="ungrouped-items-list">
                {% for item in ungrouped_items %}
                <div class="d-flex align-items-center justify-content-between py-1 border-bottom item-row" data-item-pk="{{ item.pk }}">
                  <span class="small">
                    <i class="fa-solid {% if item.entity.kind == 'catalog_model' %}fa-cube{% else %}fa-database{% endif %} me-1 text-muted fa-sm"></i>
                    {{ item.entity_version.metadata.display_name|default:item.entity_version.metadata.name|default:item.entity.name }}
                  </span>
                  <input type="hidden" name="ungrouped_items" value="{{ item.pk }}">
                  <button type="button" class="btn btn-sm btn-link text-danger p-0 remove-item-btn" title="Remove from catalog">
                    <i class="fa-solid fa-xmark fa-sm"></i>
                  </button>
                </div>
                {% endfor %}
              </div>
              <button type="button" class="btn btn-sm btn-outline-secondary add-items-btn"
                      data-target="ungrouped_items"
                      data-group-label="Ungrouped"
                      data-modal-id="picker-modal-ungrouped">
                <i class="fa-solid fa-plus me-1"></i>Add Items
              </button>
            </div>

            {# Add new group #}
            <div class="d-flex align-items-center gap-2 mb-4" id="add-group-row">
              <input type="text" id="new-group-name-input" class="form-control form-control-sm"
                     placeholder="New group name..." style="max-width:260px;" />
              <button type="button" class="btn btn-sm btn-outline-primary" id="add-group-btn">
                <i class="fa-solid fa-plus me-1"></i>Add Group
              </button>
            </div>

            <div class="d-flex justify-content-end">
              <button type="submit" class="btn btn-sm" style="background-color:#0079C2;color:#fff;">
                <i class="fa-solid fa-floppy-disk me-1"></i>Save
              </button>
            </div>
          </form>

          {% else %}
          {# Read-only view #}
          {% for gd in groups_with_items %}
          <div class="mb-3">
            <p class="fw-semibold small mb-1">{{ gd.group.name }}</p>
            {% for item in gd.items %}
            <div class="py-1 border-bottom small text-muted">
              <i class="fa-solid {% if item.entity.kind == 'catalog_model' %}fa-cube{% else %}fa-database{% endif %} me-1 fa-sm"></i>
              {{ item.entity_version.metadata.display_name|default:item.entity_version.metadata.name|default:item.entity.name }}
            </div>
            {% empty %}
            <p class="text-muted small">No items in this group.</p>
            {% endfor %}
          </div>
          {% endfor %}
          {% if ungrouped_items %}
          <div class="mb-3">
            <p class="fw-semibold small mb-1 text-muted">Ungrouped</p>
            {% for item in ungrouped_items %}
            <div class="py-1 border-bottom small text-muted">
              <i class="fa-solid {% if item.entity.kind == 'catalog_model' %}fa-cube{% else %}fa-database{% endif %} me-1 fa-sm"></i>
              {{ item.entity_version.metadata.display_name|default:item.entity_version.metadata.name|default:item.entity.name }}
            </div>
            {% endfor %}
          </div>
          {% endif %}
          {% if not groups_with_items and not ungrouped_items %}
          <p class="text-muted small">No items in this catalog yet.</p>
          {% endif %}
          {% endif %}

        </div>
      </div>
    </div>

    {# Right column #}
    <div class="col-lg-4">

      {# Visibility card #}
      {% if is_admin %}
      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header border-bottom" style="background-color:#e8f4fb;">
          <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-eye me-2" style="color:#0079C2;"></i>Visibility</h6>
        </div>
        <div class="card-body small">
          <form method="post" action="{% url 'catalog_update' catalog.pk %}">
            {% csrf_token %}
            <input type="hidden" name="name" value="{{ catalog.name }}">
            <input type="hidden" name="description" value="{{ catalog.description }}">
            {% for gd in groups_with_items %}
              <input type="hidden" name="group_ids" value="{{ gd.group.pk }}">
              <input type="hidden" name="group_names" value="{{ gd.group.name }}">
              {% for item in gd.items %}
                <input type="hidden" name="group_{{ gd.group.pk }}_items" value="{{ item.pk }}">
              {% endfor %}
            {% endfor %}
            {% for item in ungrouped_items %}
              <input type="hidden" name="ungrouped_items" value="{{ item.pk }}">
            {% endfor %}
            <div class="form-check form-switch mb-3">
              <input class="form-check-input" type="checkbox" id="vis-public" name="is_public"
                     {% if catalog.is_public %}checked{% endif %}
                     onchange="this.form.submit()">
              <label class="form-check-label" for="vis-public">
                {% if catalog.is_public %}Public{% else %}Private{% endif %}
              </label>
            </div>
            <p class="text-muted mb-0" style="font-size:0.75rem;">
              {% if catalog.is_public %}All users can see this catalog.{% else %}Only bound access groups can see this catalog.{% endif %}
            </p>
          </form>
        </div>
      </div>
      {% endif %}

      {# Collaborators #}
      <div class="card border-0 shadow-sm mb-4" id="collaborators-panel-body">
        {% include "partials/collaborators.html" %}
      </div>

      {# Record Info #}
      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header border-bottom" style="background-color:#e8f4fb;">
          <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-circle-info me-2" style="color:#0079C2;"></i>Record Info</h6>
        </div>
        <div class="card-body small">
          <p class="text-muted mb-1">Created by</p>
          <p class="mb-2">{% if catalog.created_by %}{{ catalog.created_by.get_full_name|default:catalog.created_by.email }}{% else %}—{% endif %}</p>
          <p class="text-muted mb-1">Created</p>
          <p class="mb-0">{{ catalog.created_at|date:"Y-m-d" }}</p>
        </div>
      </div>

    </div>
  </div>
</div>

{# Item picker modals — one per group + one for ungrouped #}
{% if is_admin %}

{# All visible items as JSON for the picker #}
<script>
const ALL_ITEMS = [
  {% for item in all_visible_items %}
  {
    pk: {{ item.pk }},
    name: "{{ item.entity_version.metadata.display_name|default:item.entity_version.metadata.name|default:item.entity.name|escapejs }}",
    kind: "{{ item.entity.kind }}"
  }{% if not forloop.last %},{% endif %}
  {% endfor %}
];
</script>

{# Generic picker modal (reused by JS) #}
<div class="modal fade" id="item-picker-modal" tabindex="-1" aria-hidden="true">
  <div class="modal-dialog modal-dialog-scrollable">
    <div class="modal-content">
      <div class="modal-header">
        <h6 class="modal-title fw-semibold" id="picker-modal-title">Add Items</h6>
        <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
      </div>
      <div class="modal-body">
        <input type="text" id="picker-search" class="form-control form-control-sm mb-3"
               placeholder="Search items..." />
        <div id="picker-list" style="max-height:360px;overflow-y:auto;"></div>
      </div>
      <div class="modal-footer">
        <button type="button" class="btn btn-outline-secondary btn-sm" data-bs-dismiss="modal">Cancel</button>
        <button type="button" class="btn btn-sm" style="background-color:#0079C2;color:#fff;" id="picker-confirm">
          Add Selected
        </button>
      </div>
    </div>
  </div>
</div>

{# Delete confirm modal #}
<div class="modal fade" id="deleteModal" tabindex="-1" aria-hidden="true">
  <div class="modal-dialog modal-dialog-centered">
    <div class="modal-content">
      <div class="modal-header">
        <h6 class="modal-title fw-semibold"><i class="fa-solid fa-triangle-exclamation me-2 text-danger"></i>Delete Catalog</h6>
        <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
      </div>
      <div class="modal-body small">
        This will permanently delete <strong>{{ catalog.name }}</strong> and remove all group assignments. This action cannot be undone.
      </div>
      <div class="modal-footer">
        <button type="button" class="btn btn-outline-secondary btn-sm" data-bs-dismiss="modal">Cancel</button>
        {# Delete view not yet implemented — placeholder POST #}
        <form method="post" action="#">
          {% csrf_token %}
          <button type="submit" class="btn btn-danger btn-sm">Delete</button>
        </form>
      </div>
    </div>
  </div>
</div>

<script>
(function () {
  'use strict';

  let currentTargetName = null;   // e.g. "group_3_items" or "ungrouped_items"
  let currentTargetList = null;   // the items-list div
  const pickerModal = new bootstrap.Modal(document.getElementById('item-picker-modal'));

  // ---- Remove item from a list ----
  document.addEventListener('click', function (e) {
    const removeBtn = e.target.closest('.remove-item-btn');
    if (removeBtn) {
      e.preventDefault();
      removeBtn.closest('.item-row').remove();
    }
  });

  // ---- Remove group ----
  document.addEventListener('click', function (e) {
    const removeGroupBtn = e.target.closest('.remove-group-btn');
    if (removeGroupBtn) {
      e.preventDefault();
      const section = removeGroupBtn.closest('.group-section');
      // Move hidden inputs for items to ungrouped before removing
      const ungroupedList = document.getElementById('ungrouped-items-list');
      section.querySelectorAll('.item-row').forEach(function (row) {
        const pk = row.dataset.itemPk;
        // Add to ungrouped if not already there
        const exists = ungroupedList.querySelector(`[data-item-pk="${pk}"]`);
        if (!exists) {
          const clone = row.cloneNode(true);
          // Fix the hidden input name to ungrouped_items
          const hiddenInput = clone.querySelector('input[type=hidden]');
          if (hiddenInput) { hiddenInput.name = 'ungrouped_items'; }
          ungroupedList.appendChild(clone);
        }
      });
      section.remove();
    }
  });

  // ---- Add Group button ----
  document.getElementById('add-group-btn').addEventListener('click', function () {
    const nameInput = document.getElementById('new-group-name-input');
    const name = nameInput.value.trim();
    if (!name) return;

    const idx = document.querySelectorAll('.new-group-section').length;
    const container = document.getElementById('groups-container');
    const div = document.createElement('div');
    div.className = 'group-section new-group-section border rounded p-3 mb-3';
    div.innerHTML = `
      <input type="hidden" name="new_group_names" value="${name}">
      <div class="d-flex align-items-center justify-content-between mb-2">
        <span class="fw-semibold small">${name}</span>
        <button type="button" class="btn btn-sm btn-outline-danger ms-2 remove-group-btn">
          <i class="fa-solid fa-xmark fa-sm"></i> Remove Group
        </button>
      </div>
      <div class="group-items-list mb-2 new-group-items-list" id="new-group-items-${idx}"></div>
      <button type="button" class="btn btn-sm btn-outline-secondary add-items-btn"
              data-target="new_group_${idx}_items"
              data-group-label="${name}"
              data-modal-id="new-group-${idx}">
        <i class="fa-solid fa-plus me-1"></i>Add Items
      </button>
    `;
    container.appendChild(div);
    nameInput.value = '';
  });

  // ---- Open item picker modal ----
  document.addEventListener('click', function (e) {
    const addBtn = e.target.closest('.add-items-btn');
    if (!addBtn) return;
    e.preventDefault();

    currentTargetName = addBtn.dataset.target;
    const modalId = addBtn.dataset.modalId;
    // find the nearest items list
    const section = addBtn.closest('.group-section, .border.rounded.p-3.mb-3');
    currentTargetList = section ? section.querySelector('.group-items-list') : null;

    document.getElementById('picker-modal-title').textContent = 'Add Items — ' + (addBtn.dataset.groupLabel || '');
    renderPickerList('');
    document.getElementById('picker-search').value = '';
    pickerModal.show();
  });

  // ---- Picker search ----
  document.getElementById('picker-search').addEventListener('input', function () {
    renderPickerList(this.value.trim().toLowerCase());
  });

  function getExistingPks() {
    const pks = new Set();
    document.querySelectorAll('.item-row').forEach(function (row) {
      pks.add(parseInt(row.dataset.itemPk));
    });
    return pks;
  }

  function renderPickerList(query) {
    const existing = getExistingPks();
    const list = document.getElementById('picker-list');
    const filtered = ALL_ITEMS.filter(function (item) {
      return !existing.has(item.pk) && (!query || item.name.toLowerCase().includes(query));
    });
    if (filtered.length === 0) {
      list.innerHTML = '<p class="text-muted small text-center py-3">No items available.</p>';
      return;
    }
    list.innerHTML = filtered.map(function (item) {
      const icon = item.kind === 'catalog_model' ? 'fa-cube' : 'fa-database';
      return `<div class="form-check py-1 border-bottom">
        <input class="form-check-input" type="checkbox" value="${item.pk}" id="pick-${item.pk}" data-name="${item.name}" data-kind="${item.kind}">
        <label class="form-check-label small" for="pick-${item.pk}">
          <i class="fa-solid ${icon} me-1 text-muted fa-sm"></i>${item.name}
        </label>
      </div>`;
    }).join('');
  }

  // ---- Confirm picker selection ----
  document.getElementById('picker-confirm').addEventListener('click', function () {
    const checked = document.querySelectorAll('#picker-list input[type=checkbox]:checked');
    checked.forEach(function (cb) {
      const pk = cb.value;
      const name = cb.dataset.name;
      const kind = cb.dataset.kind;
      const icon = kind === 'catalog_model' ? 'fa-cube' : 'fa-database';
      const row = document.createElement('div');
      row.className = 'd-flex align-items-center justify-content-between py-1 border-bottom item-row';
      row.dataset.itemPk = pk;
      row.innerHTML = `
        <span class="small">
          <i class="fa-solid ${icon} me-1 text-muted fa-sm"></i>${name}
        </span>
        <input type="hidden" name="${currentTargetName}" value="${pk}">
        <button type="button" class="btn btn-sm btn-link text-danger p-0 remove-item-btn" title="Remove">
          <i class="fa-solid fa-xmark fa-sm"></i>
        </button>
      `;
      if (currentTargetList) {
        currentTargetList.appendChild(row);
      }
    });
    pickerModal.hide();
  });

})();
</script>
{% endif %}

{% endblock content %}
```

- [ ] **Step 2: Verify the page renders without errors**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_detail_view --settings pipes.settings.local
```
Expected: All tests still pass (template render is tested implicitly via `response.status_code == 200`).

- [ ] **Step 3: Commit**

```bash
git add pipes/catalog/templates/catalog-detail.html
git commit -m "feat(catalog): add catalog-detail.html template with inline group/item editor"
```

---

## Task 7: Wire up remaining references and update docs

**Files:**
- Modify: `pipes/catalog/templates/catalog-list.html` — verify catalog name links point to `catalog_detail`
- Modify: `docs/ADRs/0012-catalog-design.md` — update URL section, add create/detail/update sections

- [ ] **Step 1: Run the full catalog test suite**

```bash
docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local
```
Expected: All tests pass.

- [ ] **Step 2: Update ADR 0012**

In `docs/ADRs/0012-catalog-design.md`, update the `**Updated:**` date to `2026-06-30` and add/update these sections:

**URL Structure section** — replace existing URL table with:
```
GET       /catalogs/               → CatalogListView     (catalog_list)
GET/POST  /catalogs/create/        → CatalogCreateView   (catalog_create)
GET       /catalogs/<pk>/          → CatalogDetailView   (catalog_detail)
POST      /catalogs/<pk>/update/   → CatalogUpdateView   (catalog_update)
POST      /catalogs/<pk>/access/add/              → CatalogAccessGroupAddView   (catalog_access_group_add)
POST      /catalogs/<pk>/access/<gid>/revoke/     → CatalogAccessGroupRevokeView (catalog_access_group_revoke)
GET  /catalog/models/              → CatalogModelListView  (catalog_model_list)
... (all other /catalog/* URLs unchanged)
```

**Add new section after §13:**

```markdown
### 15. CatalogCreateView (`/catalogs/create/`)

Any authenticated user can create a catalog. Fields: `name` (required), `description`, `is_public`
(checkbox, default False). On POST success: creates `Catalog`, creates
`UserResourceBinding(user, catalog, role=Admin)` for creator, redirects to `catalog_detail/<pk>/`.
Breadcrumb: `Catalogs / New Catalog`.

### 16. CatalogDetailView (`/catalogs/<pk>/`)

Visible to users who can see the catalog via `get_visible_catalogs()`.
Two-column layout. Left col: Catalog Info card (read-only) + Groups & Items card (editable for
Admin, read-only for others). Right col: Visibility card (Admin toggle), Collaborators panel
(HTMX, via `CatalogAccessGroupAddView` / `CatalogAccessGroupRevokeView`), Record Info.
The item picker is a Bootstrap modal with client-side JS search over `all_visible_items` loaded
at page load. Breadcrumb: `Catalogs / Catalog[pk]`.

### 17. CatalogUpdateView (`POST /catalogs/<pk>/update/`)

Admin-only (403 otherwise). Commits all edits in one transaction: catalog metadata update,
group deletions (items moved to ungrouped), group renames, new group creation, item M2M
reconciliation. Redirects to `catalog_detail/<pk>/` with success flash message.
```

- [ ] **Step 3: Commit docs**

```bash
git add docs/ADRs/0012-catalog-design.md
git commit -m "docs: update ADR 0012 with catalog create/detail/update URL and view docs"
```

---

## Task 8: Final integration smoke test

- [ ] **Step 1: Run full catalog and access test suites**

```bash
docker compose exec app python manage.py test pipes.catalog pipes.access --settings pipes.settings.local
```
Expected: All tests pass, no errors.

- [ ] **Step 2: Manual smoke test checklist**

1. Log in as any user → go to `/catalogs/` → click `+ Catalog` → fill name → submit → confirm redirect to `/catalogs/<pk>/`
2. On detail page: confirm Admin badge on right col → add a group → add items → click Save → confirm items appear
3. Confirm non-owner sees read-only view on a public catalog
4. Click visibility toggle → confirm `is_public` flips
5. Add an access group via the Collaborators panel → confirm HTMX updates without page reload

- [ ] **Step 3: Final commit if any fixes were needed**

```bash
git add -p
git commit -m "fix(catalog): integration fixes from smoke test"
```
