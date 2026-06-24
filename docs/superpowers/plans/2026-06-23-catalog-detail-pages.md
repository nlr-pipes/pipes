# Catalog Detail Pages Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace stub catalog detail views with full two-column detail pages (metadata left, sources/collaborators/record-info right) and add Admin-only delete views for both catalog models and catalog datasets.

**Architecture:** Each detail view fetches a `CatalogEntry` via `get_visible_catalog_entries` (404 for unauthorized), then builds context with `collaborators_context` and source configs. Delete views require Admin role, call `entity.delete()`, and redirect to list. Two tasks — model first, dataset second — each independently testable.

**Tech Stack:** Django 6, Bootstrap 5, Font Awesome, `collaborators_context` + `user_has_role_on_object` from `pipes.access.utils`.

## Global Constraints

- Run tests with: `docker compose exec app python manage.py test <test-path> --settings pipes.settings.local`
- Django app label: `pipes.catalog`
- `get_visible_catalog_entries(user, kind)` is in `pipes.catalog.utils` — use this for all 404 guards
- `collaborators_context(request, entity, add_url_name='entity_access_group_add', revoke_url_name='entity_access_group_revoke')` returns: `collaborator_rows`, `is_admin`, `access_groups`, etc.
- `user_has_role_on_object(user, entity, min_level=4)` — Admin check (level 4)
- Detail views: `LoginRequiredMixin`
- Delete views: `LoginRequiredMixin` + Admin role (level 4) + `POST` only
- On delete: `entity.delete()` — cascades to `EntityVersion` + `CatalogEntry` via FK CASCADE
- Layout: `container-fluid` > `m-3` > `row` with `col-lg-8` (left) + `col-lg-4` (right)
- Source configs: `entity.config_records.filter(context_kind=entity.kind).order_by('-created_at')`
- Source config link: `{% url 'catalog_config_record_update' cfg.pk %}?kind={{ cfg.context_kind }}`
- Card avatar: `32×32px`, `border-radius: 4px`, blue `#0079C2` for models / green `#7DA544` for datasets
- No new CSS needed — reuse existing catalog.css classes

---

## File Map

| File | Action |
|------|--------|
| `pipes/catalog/views/CatalogModelDetailView.py` | Replace stub |
| `pipes/catalog/views/CatalogModelDeleteView.py` | Create |
| `pipes/catalog/views/CatalogDatasetDetailView.py` | Replace stub |
| `pipes/catalog/views/CatalogDatasetDeleteView.py` | Create |
| `pipes/catalog/views/__init__.py` | Add delete view exports |
| `pipes/catalog/urls.py` | Add delete routes |
| `pipes/catalog/templates/catalog-model-detail.html` | Create |
| `pipes/catalog/templates/catalog-dataset-detail.html` | Create |
| `pipes/catalog/tests/test_catalog_model_detail_view.py` | Create |
| `pipes/catalog/tests/test_catalog_dataset_detail_view.py` | Create |

---

### Task 1: Catalog Model Detail + Delete

**Files:**
- Modify: `pipes/catalog/views/CatalogModelDetailView.py`
- Create: `pipes/catalog/views/CatalogModelDeleteView.py`
- Modify: `pipes/catalog/views/__init__.py`
- Modify: `pipes/catalog/urls.py`
- Create: `pipes/catalog/templates/catalog-model-detail.html`
- Create: `pipes/catalog/tests/test_catalog_model_detail_view.py`

**Interfaces:**
- Consumes: `get_visible_catalog_entries(user, 'catalog_model')` from `pipes.catalog.utils`; `collaborators_context` + `user_has_role_on_object` from `pipes.access.utils`
- Produces: `catalog_model_detail` (GET) and `catalog_model_delete` (POST) URL names — used by `catalog-model-list.html` (cards already link to `catalog_model_detail`)

- [ ] **Step 1: Write failing tests**

Create `pipes/catalog/tests/test_catalog_model_detail_view.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import CatalogEntry
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog_model_entry(name, is_public=True, user=None):
    e = Entity.objects.create(family='default', kind='catalog_model', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name,
            'catalog_schema': 'default_catalog_model',
            'type': 'Capacity Expansion',
            'description': f'Description of {name}',
            'requirements': {},
            'other': {},
        },
    )
    entry = CatalogEntry.objects.create(
        entity=e, entity_version=ev, catalog_version=1,
        is_public=is_public, published_by=user,
    )
    return e, ev, entry


class CatalogModelDetailViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.other = User.objects.create_user(username='u2', password='pass')

    def _bind(self, user, entity):
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=user, content_type=ct, object_id=entity.pk, role=self.admin_role,
        )

    def test_page_loads_for_authorized_user(self):
        e, ev, entry = make_catalog_model_entry('m1', is_public=False, user=self.user)
        self._bind(self.user, e)
        self.client.force_login(self.user)
        url = reverse('catalog_model_detail', kwargs={'pk': entry.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_public_entry_loads_for_any_logged_in_user(self):
        _, _, entry = make_catalog_model_entry('pub', is_public=True)
        self.client.force_login(self.other)
        url = reverse('catalog_model_detail', kwargs={'pk': entry.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_private_entry_returns_404_for_unauthorized(self):
        _, _, entry = make_catalog_model_entry('priv', is_public=False)
        self.client.force_login(self.other)
        url = reverse('catalog_model_detail', kwargs={'pk': entry.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_anonymous_redirects_to_login(self):
        _, _, entry = make_catalog_model_entry('pub', is_public=True)
        url = reverse('catalog_model_detail', kwargs={'pk': entry.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])

    def test_context_has_required_keys(self):
        _, _, entry = make_catalog_model_entry('pub', is_public=True)
        self.client.force_login(self.user)
        url = reverse('catalog_model_detail', kwargs={'pk': entry.pk})
        response = self.client.get(url)
        self.assertIn('entry', response.context)
        self.assertIn('entity', response.context)
        self.assertIn('meta', response.context)
        self.assertIn('source_configs', response.context)

    def test_admin_can_delete(self):
        e, _, entry = make_catalog_model_entry('to_delete', is_public=False, user=self.user)
        self._bind(self.user, e)
        self.client.force_login(self.user)
        url = reverse('catalog_model_delete', kwargs={'pk': entry.pk})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Entity.objects.filter(pk=e.pk).exists())

    def test_non_admin_cannot_delete(self):
        e, _, entry = make_catalog_model_entry('nodelete', is_public=True)
        viewer_role = make_role('Viewer', 1)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.other, content_type=ct, object_id=e.pk, role=viewer_role,
        )
        self.client.force_login(self.other)
        url = reverse('catalog_model_delete', kwargs={'pk': entry.pk})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Entity.objects.filter(pk=e.pk).exists())
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_model_detail_view --settings pipes.settings.local
```

Expected: errors — `NoReverseMatch: 'catalog_model_detail'` (view not yet a real page)

- [ ] **Step 3: Replace `pipes/catalog/views/CatalogModelDetailView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import collaborators_context
from pipes.catalog.utils import get_visible_catalog_entries
from pipes.config.models import ConfigRecord


class CatalogModelDetailView(LoginRequiredMixin, View):
    def get(self, request, pk, *args, **kwargs):
        entry = get_object_or_404(
            get_visible_catalog_entries(request.user, 'catalog_model').select_related(
                'entity', 'entity_version', 'published_by'
            ),
            pk=pk,
        )
        entity = entry.entity
        ctx = {
            'entry': entry,
            'entity': entity,
            'meta': entry.entity_version.metadata,
        }
        ctx.update(collaborators_context(
            request, entity,
            add_url_name='entity_access_group_add',
            revoke_url_name='entity_access_group_revoke',
        ))
        ctx['source_configs'] = entity.config_records.filter(
            context_kind='catalog_model'
        ).order_by('-created_at')
        return render(request, 'catalog-model-detail.html', ctx)
```

- [ ] **Step 4: Create `pipes/catalog/views/CatalogModelDeleteView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.utils import get_visible_catalog_entries


class CatalogModelDeleteView(LoginRequiredMixin, View):
    def post(self, request, pk, *args, **kwargs):
        entry = get_object_or_404(
            get_visible_catalog_entries(request.user, 'catalog_model'),
            pk=pk,
        )
        entity = entry.entity
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=4):
            raise PermissionDenied
        entity.delete()
        return redirect(reverse('catalog_model_list'))
```

- [ ] **Step 5: Update `pipes/catalog/views/__init__.py`**

```python
from .CatalogView import CatalogView
from .CatalogModelListView import CatalogModelListView
from .CatalogModelDetailView import CatalogModelDetailView
from .CatalogModelDeleteView import CatalogModelDeleteView
from .CatalogDatasetListView import CatalogDatasetListView
from .CatalogDatasetDetailView import CatalogDatasetDetailView
```

- [ ] **Step 6: Update `pipes/catalog/urls.py`**

```python
from django.urls import path

from .views import (
    CatalogView,
    CatalogModelListView,
    CatalogModelDetailView,
    CatalogModelDeleteView,
    CatalogDatasetListView,
    CatalogDatasetDetailView,
)

urlpatterns = [
    path('catalog/', CatalogView.as_view(), name='catalog'),
    path('catalog/models/', CatalogModelListView.as_view(), name='catalog_model_list'),
    path('catalog/models/<int:pk>/', CatalogModelDetailView.as_view(), name='catalog_model_detail'),
    path('catalog/models/<int:pk>/delete/', CatalogModelDeleteView.as_view(), name='catalog_model_delete'),
    path('catalog/datasets/', CatalogDatasetListView.as_view(), name='catalog_dataset_list'),
    path('catalog/datasets/<int:pk>/', CatalogDatasetDetailView.as_view(), name='catalog_dataset_detail'),
]
```

- [ ] **Step 7: Create `pipes/catalog/templates/catalog-model-detail.html`**

```django
{% extends "base.html" %}
{% load static %}

{% block title %}{{ meta.display_name|default:meta.name }} | Catalog | PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/catalog.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'catalog' %}">Catalog</a></li>
      <li class="breadcrumb-item"><a href="{% url 'catalog_model_list' %}">Models</a></li>
      <li class="breadcrumb-item active" aria-current="page">{{ meta.display_name|default:meta.name }}</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "catalog-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid">
  <div class="m-3">
    <div class="row g-4">

      {# Left column — metadata #}
      <div class="col-lg-8">
        <div class="card border-0 shadow-sm">
          <div class="card-body">

            {# Header #}
            <div class="d-flex align-items-center gap-3 mb-4">
              <div class="catalog-card-avatar flex-shrink-0">
                <i class="fa-solid fa-cube"></i>
              </div>
              <div>
                <h2 class="h4 mb-1 fw-bold">{{ meta.display_name|default:meta.name }}</h2>
                {% if meta.type %}
                  <span class="catalog-type-badge
                    {% if 'capacity' in meta.type|lower %}badge-blue
                    {% elif 'demand' in meta.type|lower or 'load' in meta.type|lower %}badge-green
                    {% elif 'production' in meta.type|lower or 'cost' in meta.type|lower %}badge-orange
                    {% else %}badge-gray{% endif %}">
                    {{ meta.type }}
                  </span>
                {% endif %}
              </div>
            </div>

            {# Overview #}
            {% if meta.description %}
            <div class="mb-4">
              <h6 class="text-muted text-uppercase fw-semibold mb-2" style="font-size:0.7rem;">Overview</h6>
              <p class="mb-0">{{ meta.description }}</p>
            </div>
            {% endif %}

            {# Details #}
            <div class="mb-4">
              <h6 class="text-muted text-uppercase fw-semibold mb-2" style="font-size:0.7rem;">Details</h6>
              <dl class="row g-0 small mb-0">
                {% if meta.catalog_schema %}
                <dt class="col-4 text-muted fw-normal py-1">Schema</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ meta.catalog_schema }}</dd>
                {% endif %}
                {% if meta.schema_version %}
                <dt class="col-4 text-muted fw-normal py-1">Schema Version</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ meta.schema_version }}</dd>
                {% endif %}
                {% if meta.type %}
                <dt class="col-4 text-muted fw-normal py-1">Type</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ meta.type }}</dd>
                {% endif %}
              </dl>
            </div>

            {# Requirements #}
            {% if meta.requirements %}
            <div class="mb-4">
              <h6 class="text-muted text-uppercase fw-semibold mb-2" style="font-size:0.7rem;">Requirements</h6>
              <dl class="row g-0 small mb-0">
                {% for k, v in meta.requirements.items %}
                <dt class="col-4 text-muted fw-normal py-1">{{ k }}</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ v }}</dd>
                {% endfor %}
              </dl>
            </div>
            {% endif %}

            {# Other #}
            {% if meta.other %}
            <div class="mb-0">
              <h6 class="text-muted text-uppercase fw-semibold mb-2" style="font-size:0.7rem;">Other</h6>
              <dl class="row g-0 small mb-0">
                {% for k, v in meta.other.items %}
                <dt class="col-4 text-muted fw-normal py-1">{{ k }}</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ v }}</dd>
                {% endfor %}
              </dl>
            </div>
            {% endif %}

          </div>
        </div>
      </div>

      {# Right column #}
      <div class="col-lg-4">

        {# Sources #}
        <div class="card border-0 shadow-sm mb-4">
          <div class="card-header border-bottom" style="background-color:#e8f4fb;">
            <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-file-import me-2" style="color:#0079C2;"></i>Sources</h6>
            <p class="text-muted mb-0 mt-1" style="font-size:0.75rem;">Config records that published this entry.</p>
          </div>
          <div class="card-body small">
            {% if source_configs %}
              {% for cfg in source_configs %}
              <div class="d-flex justify-content-between align-items-start mb-2">
                <div>
                  <p class="mb-0 fw-medium"><a href="{% url 'catalog_config_record_update' cfg.pk %}?kind={{ cfg.context_kind }}">{{ cfg.name }}</a></p>
                  <p class="text-muted mb-0">{{ cfg.format }}
                    &middot;
                    {% if cfg.status == 'SUBMITTED' %}
                      <span class="badge" style="font-size:0.6rem;background-color:#0079C2;">Submitted</span>
                    {% elif cfg.status == 'VALIDATED' %}
                      <span class="badge" style="font-size:0.6rem;background-color:#7DA544;">Validated</span>
                    {% else %}
                      <span class="badge bg-secondary" style="font-size:0.6rem;">Draft</span>
                    {% endif %}
                  </p>
                </div>
                <a href="{% url 'catalog_config_record_update' cfg.pk %}?kind={{ cfg.context_kind }}" class="btn btn-sm btn-outline-secondary ms-2" title="View config">
                  <i class="fa-solid fa-arrow-up-right-from-square"></i>
                </a>
              </div>
              {% endfor %}
            {% else %}
              <p class="text-muted mb-0">—</p>
            {% endif %}
          </div>
        </div>

        {# Collaborators #}
        <div class="card border-0 shadow-sm mb-4">
          <div class="card-header border-bottom" style="background-color:#e8f4fb;">
            <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-users me-2" style="color:#0079C2;"></i>Collaborators</h6>
            <p class="text-muted mb-0 mt-1" style="font-size:0.75rem;">Users with access to this entry.</p>
          </div>
          {% if collaborator_rows %}
          <div class="table-responsive ps-3">
            <table class="table table-sm k-table mb-0" style="font-size:0.8rem;">
              <thead><tr><th>Email</th><th>Full Name</th><th>Group</th><th>Role</th></tr></thead>
              <tbody>
                {% for row in collaborator_rows %}
                <tr>
                  <td>{{ row.user.email }}</td>
                  <td>{{ row.user.get_full_name|default:"—" }}</td>
                  <td>{{ row.group.name|default:"—" }}</td>
                  <td>
                    {% with rn=row.role.name %}
                    <span class="badge rounded-pill" style="font-size:0.65rem;background-color:{% if rn == 'Admin' %}#0079C2{% elif rn == 'Editor' %}#7DA544{% elif rn == 'Contributor' %}#00A3E4{% else %}#626D72{% endif %};">{{ rn }}</span>
                    {% endwith %}
                  </td>
                </tr>
                {% endfor %}
              </tbody>
            </table>
          </div>
          {% else %}
          <div class="card-body small">
            <p class="text-muted mb-0">No collaborators yet.{% if not is_admin %} Contact an Admin to request access.{% endif %}</p>
          </div>
          {% endif %}
        </div>

        {# Record Info #}
        <div class="card border-0 shadow-sm mb-4">
          <div class="card-header border-bottom" style="background-color:#e8f4fb;">
            <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-circle-info me-2" style="color:#0079C2;"></i>Record Info</h6>
          </div>
          <div class="card-body small">
            <p class="text-muted mb-1">Published by</p>
            <p class="mb-2">{{ entry.published_by.get_full_name|default:entry.published_by.email|default:"—" }}</p>
            <p class="text-muted mb-1">Published</p>
            <p class="mb-2">{{ entry.published_at|date:"Y-m-d" }}</p>
            <p class="text-muted mb-1">Catalog Version</p>
            <p class="mb-2">{{ entry.catalog_version }}</p>
            <p class="text-muted mb-1">Visibility</p>
            <p class="mb-0">
              {% if entry.is_public %}
                <span class="catalog-public-badge">Public</span>
              {% else %}
                <span class="badge bg-secondary" style="font-size:0.7rem;">Private</span>
              {% endif %}
            </p>
          </div>
          {% if is_admin %}
          <div class="card-footer bg-transparent border-top pt-3">
            <button type="button" class="btn btn-outline-danger btn-sm" data-bs-toggle="modal" data-bs-target="#deleteModal">
              <i class="fa-solid fa-trash me-1"></i>Delete
            </button>
          </div>
          {% endif %}
        </div>

      </div>
    </div>
  </div>
</div>

{# Delete modal #}
{% if is_admin %}
<div class="modal fade" id="deleteModal" tabindex="-1" aria-hidden="true">
  <div class="modal-dialog modal-dialog-centered">
    <div class="modal-content">
      <div class="modal-header">
        <h6 class="modal-title fw-semibold"><i class="fa-solid fa-triangle-exclamation me-2 text-danger"></i>Delete Catalog Model</h6>
        <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
      </div>
      <div class="modal-body small">
        This will permanently delete <strong>{{ meta.display_name|default:meta.name }}</strong> and all associated data. This action cannot be undone.
      </div>
      <div class="modal-footer">
        <button type="button" class="btn btn-outline-secondary btn-sm" data-bs-dismiss="modal">Cancel</button>
        <form method="post" action="{% url 'catalog_model_delete' entry.pk %}">
          {% csrf_token %}
          <button type="submit" class="btn btn-danger btn-sm">Delete</button>
        </form>
      </div>
    </div>
  </div>
</div>
{% endif %}
{% endblock content %}
```

- [ ] **Step 8: Run all catalog tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests --settings pipes.settings.local
```

Expected: `Ran 33 tests` — OK (26 existing + 7 new)

- [ ] **Step 9: Commit**

```bash
git add pipes/catalog/views/CatalogModelDetailView.py \
        pipes/catalog/views/CatalogModelDeleteView.py \
        pipes/catalog/views/__init__.py \
        pipes/catalog/urls.py \
        pipes/catalog/templates/catalog-model-detail.html \
        pipes/catalog/tests/test_catalog_model_detail_view.py
git commit -m "feat: add CatalogModelDetailView and CatalogModelDeleteView"
```

---

### Task 2: Catalog Dataset Detail + Delete

**Files:**
- Modify: `pipes/catalog/views/CatalogDatasetDetailView.py`
- Create: `pipes/catalog/views/CatalogDatasetDeleteView.py`
- Modify: `pipes/catalog/views/__init__.py`
- Modify: `pipes/catalog/urls.py`
- Create: `pipes/catalog/templates/catalog-dataset-detail.html`
- Create: `pipes/catalog/tests/test_catalog_dataset_detail_view.py`

**Interfaces:**
- Consumes: same utilities as Task 1 but for `catalog_dataset` kind
- Produces: `catalog_dataset_detail` (GET) and `catalog_dataset_delete` (POST) URL names — used by `catalog-dataset-list.html` (cards already link to `catalog_dataset_detail`)

- [ ] **Step 1: Write failing tests**

Create `pipes/catalog/tests/test_catalog_dataset_detail_view.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import CatalogEntry
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog_dataset_entry(name, is_public=True, user=None):
    e = Entity.objects.create(family='default', kind='catalog_dataset', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name,
            'version': '1.0.0',
            'description': f'Description of {name}',
            'data_format': 'parquet',
            'location': {'system': 'nrel_hpc', 'path': '/data/test'},
        },
    )
    entry = CatalogEntry.objects.create(
        entity=e, entity_version=ev, catalog_version=1,
        is_public=is_public, published_by=user,
    )
    return e, ev, entry


class CatalogDatasetDetailViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.other = User.objects.create_user(username='u2', password='pass')

    def _bind(self, user, entity):
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=user, content_type=ct, object_id=entity.pk, role=self.admin_role,
        )

    def test_page_loads_for_authorized_user(self):
        e, ev, entry = make_catalog_dataset_entry('d1', is_public=False, user=self.user)
        self._bind(self.user, e)
        self.client.force_login(self.user)
        url = reverse('catalog_dataset_detail', kwargs={'pk': entry.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_public_entry_loads_for_any_logged_in_user(self):
        _, _, entry = make_catalog_dataset_entry('pub', is_public=True)
        self.client.force_login(self.other)
        url = reverse('catalog_dataset_detail', kwargs={'pk': entry.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_private_entry_returns_404_for_unauthorized(self):
        _, _, entry = make_catalog_dataset_entry('priv', is_public=False)
        self.client.force_login(self.other)
        url = reverse('catalog_dataset_detail', kwargs={'pk': entry.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_anonymous_redirects_to_login(self):
        _, _, entry = make_catalog_dataset_entry('pub', is_public=True)
        url = reverse('catalog_dataset_detail', kwargs={'pk': entry.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])

    def test_context_has_required_keys(self):
        _, _, entry = make_catalog_dataset_entry('pub', is_public=True)
        self.client.force_login(self.user)
        url = reverse('catalog_dataset_detail', kwargs={'pk': entry.pk})
        response = self.client.get(url)
        self.assertIn('entry', response.context)
        self.assertIn('entity', response.context)
        self.assertIn('meta', response.context)
        self.assertIn('source_configs', response.context)

    def test_admin_can_delete(self):
        e, _, entry = make_catalog_dataset_entry('to_delete', is_public=False, user=self.user)
        self._bind(self.user, e)
        self.client.force_login(self.user)
        url = reverse('catalog_dataset_delete', kwargs={'pk': entry.pk})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Entity.objects.filter(pk=e.pk).exists())

    def test_non_admin_cannot_delete(self):
        e, _, entry = make_catalog_dataset_entry('nodelete', is_public=True)
        viewer_role = make_role('Viewer', 1)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.other, content_type=ct, object_id=e.pk, role=viewer_role,
        )
        self.client.force_login(self.other)
        url = reverse('catalog_dataset_delete', kwargs={'pk': entry.pk})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Entity.objects.filter(pk=e.pk).exists())
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_dataset_detail_view --settings pipes.settings.local
```

Expected: errors — `NoReverseMatch: 'catalog_dataset_detail'`

- [ ] **Step 3: Replace `pipes/catalog/views/CatalogDatasetDetailView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import collaborators_context
from pipes.catalog.utils import get_visible_catalog_entries


class CatalogDatasetDetailView(LoginRequiredMixin, View):
    def get(self, request, pk, *args, **kwargs):
        entry = get_object_or_404(
            get_visible_catalog_entries(request.user, 'catalog_dataset').select_related(
                'entity', 'entity_version', 'published_by'
            ),
            pk=pk,
        )
        entity = entry.entity
        ctx = {
            'entry': entry,
            'entity': entity,
            'meta': entry.entity_version.metadata,
        }
        ctx.update(collaborators_context(
            request, entity,
            add_url_name='entity_access_group_add',
            revoke_url_name='entity_access_group_revoke',
        ))
        ctx['source_configs'] = entity.config_records.filter(
            context_kind='catalog_dataset'
        ).order_by('-created_at')
        return render(request, 'catalog-dataset-detail.html', ctx)
```

- [ ] **Step 4: Create `pipes/catalog/views/CatalogDatasetDeleteView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.utils import get_visible_catalog_entries


class CatalogDatasetDeleteView(LoginRequiredMixin, View):
    def post(self, request, pk, *args, **kwargs):
        entry = get_object_or_404(
            get_visible_catalog_entries(request.user, 'catalog_dataset'),
            pk=pk,
        )
        entity = entry.entity
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=4):
            raise PermissionDenied
        entity.delete()
        return redirect(reverse('catalog_dataset_list'))
```

- [ ] **Step 5: Update `pipes/catalog/views/__init__.py`**

```python
from .CatalogView import CatalogView
from .CatalogModelListView import CatalogModelListView
from .CatalogModelDetailView import CatalogModelDetailView
from .CatalogModelDeleteView import CatalogModelDeleteView
from .CatalogDatasetListView import CatalogDatasetListView
from .CatalogDatasetDetailView import CatalogDatasetDetailView
from .CatalogDatasetDeleteView import CatalogDatasetDeleteView
```

- [ ] **Step 6: Update `pipes/catalog/urls.py`**

```python
from django.urls import path

from .views import (
    CatalogView,
    CatalogModelListView,
    CatalogModelDetailView,
    CatalogModelDeleteView,
    CatalogDatasetListView,
    CatalogDatasetDetailView,
    CatalogDatasetDeleteView,
)

urlpatterns = [
    path('catalog/', CatalogView.as_view(), name='catalog'),
    path('catalog/models/', CatalogModelListView.as_view(), name='catalog_model_list'),
    path('catalog/models/<int:pk>/', CatalogModelDetailView.as_view(), name='catalog_model_detail'),
    path('catalog/models/<int:pk>/delete/', CatalogModelDeleteView.as_view(), name='catalog_model_delete'),
    path('catalog/datasets/', CatalogDatasetListView.as_view(), name='catalog_dataset_list'),
    path('catalog/datasets/<int:pk>/', CatalogDatasetDetailView.as_view(), name='catalog_dataset_detail'),
    path('catalog/datasets/<int:pk>/delete/', CatalogDatasetDeleteView.as_view(), name='catalog_dataset_delete'),
]
```

- [ ] **Step 7: Create `pipes/catalog/templates/catalog-dataset-detail.html`**

```django
{% extends "base.html" %}
{% load static %}

{% block title %}{{ meta.display_name|default:meta.name }} | Catalog | PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/catalog.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'catalog' %}">Catalog</a></li>
      <li class="breadcrumb-item"><a href="{% url 'catalog_dataset_list' %}">Datasets</a></li>
      <li class="breadcrumb-item active" aria-current="page">{{ meta.display_name|default:meta.name }}</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "catalog-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid">
  <div class="m-3">
    <div class="row g-4">

      {# Left column — metadata #}
      <div class="col-lg-8">
        <div class="card border-0 shadow-sm">
          <div class="card-body">

            {# Header #}
            <div class="d-flex align-items-center gap-3 mb-4">
              <div class="catalog-card-avatar flex-shrink-0 catalog-dataset-card" style="background:#7DA544;">
                <i class="fa-solid fa-database"></i>
              </div>
              <div>
                <h2 class="h4 mb-1 fw-bold">{{ meta.display_name|default:meta.name }}</h2>
                {% if meta.data_format %}
                  <span class="catalog-type-badge
                    {% if meta.data_format|lower == 'parquet' or meta.data_format|lower == 'hdf5' %}badge-blue
                    {% elif meta.data_format|lower == 'csv' or meta.data_format|lower == 'tsv' %}badge-green
                    {% elif meta.data_format|lower == 'netcdf' or meta.data_format|lower == 'zarr' %}badge-orange
                    {% else %}badge-gray{% endif %}">
                    {{ meta.data_format }}
                  </span>
                {% endif %}
              </div>
            </div>

            {# Overview #}
            {% if meta.description %}
            <div class="mb-4">
              <h6 class="text-muted text-uppercase fw-semibold mb-2" style="font-size:0.7rem;">Overview</h6>
              <p class="mb-0">{{ meta.description }}</p>
            </div>
            {% endif %}

            {# Details #}
            <div class="mb-4">
              <h6 class="text-muted text-uppercase fw-semibold mb-2" style="font-size:0.7rem;">Details</h6>
              <dl class="row g-0 small mb-0">
                {% if meta.version %}
                <dt class="col-4 text-muted fw-normal py-1">Version</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ meta.version }}</dd>
                {% endif %}
                {% if meta.previous_version %}
                <dt class="col-4 text-muted fw-normal py-1">Previous Version</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ meta.previous_version }}</dd>
                {% endif %}
                {% if meta.data_format %}
                <dt class="col-4 text-muted fw-normal py-1">Format</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ meta.data_format }}</dd>
                {% endif %}
                {% if meta.resource_url %}
                <dt class="col-4 text-muted fw-normal py-1">Resource URL</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3"><a href="{{ meta.resource_url }}" target="_blank">{{ meta.resource_url }}</a></dd>
                {% endif %}
                {% if meta.relevant_links %}
                <dt class="col-4 text-muted fw-normal py-1">Links</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">
                  {% for link in meta.relevant_links %}
                    <a href="{{ link }}" target="_blank" class="d-block">{{ link }}</a>
                  {% endfor %}
                </dd>
                {% endif %}
              </dl>
            </div>

            {# Coverage #}
            {% if meta.weather_years or meta.model_years or meta.units or meta.scenarios or meta.sensitivities %}
            <div class="mb-4">
              <h6 class="text-muted text-uppercase fw-semibold mb-2" style="font-size:0.7rem;">Coverage</h6>
              <dl class="row g-0 small mb-0">
                {% if meta.weather_years %}
                <dt class="col-4 text-muted fw-normal py-1">Weather Years</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ meta.weather_years|join:", " }}</dd>
                {% endif %}
                {% if meta.model_years %}
                <dt class="col-4 text-muted fw-normal py-1">Model Years</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ meta.model_years|join:", " }}</dd>
                {% endif %}
                {% if meta.units %}
                <dt class="col-4 text-muted fw-normal py-1">Units</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ meta.units|join:", " }}</dd>
                {% endif %}
                {% if meta.scenarios %}
                <dt class="col-4 text-muted fw-normal py-1">Scenarios</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ meta.scenarios|join:", " }}</dd>
                {% endif %}
                {% if meta.sensitivities %}
                <dt class="col-4 text-muted fw-normal py-1">Sensitivities</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ meta.sensitivities|join:", " }}</dd>
                {% endif %}
              </dl>
            </div>
            {% endif %}

            {# Location #}
            {% if meta.location %}
            <div class="mb-4">
              <h6 class="text-muted text-uppercase fw-semibold mb-2" style="font-size:0.7rem;">Location</h6>
              <dl class="row g-0 small mb-0">
                {% for k, v in meta.location.items %}
                <dt class="col-4 text-muted fw-normal py-1">{{ k }}</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ v }}</dd>
                {% endfor %}
              </dl>
            </div>
            {% endif %}

            {# Temporal / Spatial #}
            {% if meta.temporal_info or meta.spatial_info %}
            <div class="mb-4">
              <h6 class="text-muted text-uppercase fw-semibold mb-2" style="font-size:0.7rem;">Temporal / Spatial</h6>
              <dl class="row g-0 small mb-0">
                {% if meta.temporal_info.extent %}
                <dt class="col-4 text-muted fw-normal py-1">Temporal Extent</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ meta.temporal_info.extent }}</dd>
                {% endif %}
                {% if meta.temporal_info.fidelity %}
                <dt class="col-4 text-muted fw-normal py-1">Temporal Fidelity</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ meta.temporal_info.fidelity }}</dd>
                {% endif %}
                {% if meta.spatial_info.extent %}
                <dt class="col-4 text-muted fw-normal py-1">Spatial Extent</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ meta.spatial_info.extent }}</dd>
                {% endif %}
                {% if meta.spatial_info.fidelity %}
                <dt class="col-4 text-muted fw-normal py-1">Spatial Fidelity</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ meta.spatial_info.fidelity }}</dd>
                {% endif %}
              </dl>
            </div>
            {% endif %}

            {# Source Code #}
            {% if meta.source_code %}
            {% with sc=meta.source_code %}
            {% if sc.location or sc.branch or sc.tag %}
            <div class="mb-4">
              <h6 class="text-muted text-uppercase fw-semibold mb-2" style="font-size:0.7rem;">Source Code</h6>
              <dl class="row g-0 small mb-0">
                {% if sc.location %}
                <dt class="col-4 text-muted fw-normal py-1">Repository</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3"><a href="{{ sc.location }}" target="_blank">{{ sc.location }}</a></dd>
                {% endif %}
                {% if sc.branch %}
                <dt class="col-4 text-muted fw-normal py-1">Branch</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ sc.branch }}</dd>
                {% endif %}
                {% if sc.tag %}
                <dt class="col-4 text-muted fw-normal py-1">Tag</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ sc.tag }}</dd>
                {% endif %}
              </dl>
            </div>
            {% endif %}
            {% endwith %}
            {% endif %}

            {# Schema Info #}
            {% if meta.schema_info %}
            <div class="mb-4">
              <h6 class="text-muted text-uppercase fw-semibold mb-2" style="font-size:0.7rem;">Schema Info</h6>
              <dl class="row g-0 small mb-0">
                {% for k, v in meta.schema_info.items %}
                <dt class="col-4 text-muted fw-normal py-1">{{ k }}</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ v }}</dd>
                {% endfor %}
              </dl>
            </div>
            {% endif %}

            {# Other #}
            {% if meta.other %}
            <div class="mb-0">
              <h6 class="text-muted text-uppercase fw-semibold mb-2" style="font-size:0.7rem;">Other</h6>
              <dl class="row g-0 small mb-0">
                {% for k, v in meta.other.items %}
                <dt class="col-4 text-muted fw-normal py-1">{{ k }}</dt>
                <dd class="col-8 fw-medium mb-0 py-1 ps-3">{{ v }}</dd>
                {% endfor %}
              </dl>
            </div>
            {% endif %}

          </div>
        </div>
      </div>

      {# Right column #}
      <div class="col-lg-4">

        {# Sources #}
        <div class="card border-0 shadow-sm mb-4">
          <div class="card-header border-bottom" style="background-color:#e8f4fb;">
            <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-file-import me-2" style="color:#0079C2;"></i>Sources</h6>
            <p class="text-muted mb-0 mt-1" style="font-size:0.75rem;">Config records that published this entry.</p>
          </div>
          <div class="card-body small">
            {% if source_configs %}
              {% for cfg in source_configs %}
              <div class="d-flex justify-content-between align-items-start mb-2">
                <div>
                  <p class="mb-0 fw-medium"><a href="{% url 'catalog_config_record_update' cfg.pk %}?kind={{ cfg.context_kind }}">{{ cfg.name }}</a></p>
                  <p class="text-muted mb-0">{{ cfg.format }}
                    &middot;
                    {% if cfg.status == 'SUBMITTED' %}
                      <span class="badge" style="font-size:0.6rem;background-color:#0079C2;">Submitted</span>
                    {% elif cfg.status == 'VALIDATED' %}
                      <span class="badge" style="font-size:0.6rem;background-color:#7DA544;">Validated</span>
                    {% else %}
                      <span class="badge bg-secondary" style="font-size:0.6rem;">Draft</span>
                    {% endif %}
                  </p>
                </div>
                <a href="{% url 'catalog_config_record_update' cfg.pk %}?kind={{ cfg.context_kind }}" class="btn btn-sm btn-outline-secondary ms-2" title="View config">
                  <i class="fa-solid fa-arrow-up-right-from-square"></i>
                </a>
              </div>
              {% endfor %}
            {% else %}
              <p class="text-muted mb-0">—</p>
            {% endif %}
          </div>
        </div>

        {# Collaborators #}
        <div class="card border-0 shadow-sm mb-4">
          <div class="card-header border-bottom" style="background-color:#e8f4fb;">
            <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-users me-2" style="color:#0079C2;"></i>Collaborators</h6>
            <p class="text-muted mb-0 mt-1" style="font-size:0.75rem;">Users with access to this entry.</p>
          </div>
          {% if collaborator_rows %}
          <div class="table-responsive ps-3">
            <table class="table table-sm k-table mb-0" style="font-size:0.8rem;">
              <thead><tr><th>Email</th><th>Full Name</th><th>Group</th><th>Role</th></tr></thead>
              <tbody>
                {% for row in collaborator_rows %}
                <tr>
                  <td>{{ row.user.email }}</td>
                  <td>{{ row.user.get_full_name|default:"—" }}</td>
                  <td>{{ row.group.name|default:"—" }}</td>
                  <td>
                    {% with rn=row.role.name %}
                    <span class="badge rounded-pill" style="font-size:0.65rem;background-color:{% if rn == 'Admin' %}#0079C2{% elif rn == 'Editor' %}#7DA544{% elif rn == 'Contributor' %}#00A3E4{% else %}#626D72{% endif %};">{{ rn }}</span>
                    {% endwith %}
                  </td>
                </tr>
                {% endfor %}
              </tbody>
            </table>
          </div>
          {% else %}
          <div class="card-body small">
            <p class="text-muted mb-0">No collaborators yet.{% if not is_admin %} Contact an Admin to request access.{% endif %}</p>
          </div>
          {% endif %}
        </div>

        {# Record Info #}
        <div class="card border-0 shadow-sm mb-4">
          <div class="card-header border-bottom" style="background-color:#e8f4fb;">
            <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-circle-info me-2" style="color:#0079C2;"></i>Record Info</h6>
          </div>
          <div class="card-body small">
            <p class="text-muted mb-1">Published by</p>
            <p class="mb-2">{{ entry.published_by.get_full_name|default:entry.published_by.email|default:"—" }}</p>
            <p class="text-muted mb-1">Published</p>
            <p class="mb-2">{{ entry.published_at|date:"Y-m-d" }}</p>
            <p class="text-muted mb-1">Catalog Version</p>
            <p class="mb-2">{{ entry.catalog_version }}</p>
            <p class="text-muted mb-1">Visibility</p>
            <p class="mb-0">
              {% if entry.is_public %}
                <span class="catalog-public-badge">Public</span>
              {% else %}
                <span class="badge bg-secondary" style="font-size:0.7rem;">Private</span>
              {% endif %}
            </p>
          </div>
          {% if is_admin %}
          <div class="card-footer bg-transparent border-top pt-3">
            <button type="button" class="btn btn-outline-danger btn-sm" data-bs-toggle="modal" data-bs-target="#deleteModal">
              <i class="fa-solid fa-trash me-1"></i>Delete
            </button>
          </div>
          {% endif %}
        </div>

      </div>
    </div>
  </div>
</div>

{# Delete modal #}
{% if is_admin %}
<div class="modal fade" id="deleteModal" tabindex="-1" aria-hidden="true">
  <div class="modal-dialog modal-dialog-centered">
    <div class="modal-content">
      <div class="modal-header">
        <h6 class="modal-title fw-semibold"><i class="fa-solid fa-triangle-exclamation me-2 text-danger"></i>Delete Catalog Dataset</h6>
        <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
      </div>
      <div class="modal-body small">
        This will permanently delete <strong>{{ meta.display_name|default:meta.name }}</strong> and all associated data. This action cannot be undone.
      </div>
      <div class="modal-footer">
        <button type="button" class="btn btn-outline-secondary btn-sm" data-bs-dismiss="modal">Cancel</button>
        <form method="post" action="{% url 'catalog_dataset_delete' entry.pk %}">
          {% csrf_token %}
          <button type="submit" class="btn btn-danger btn-sm">Delete</button>
        </form>
      </div>
    </div>
  </div>
</div>
{% endif %}
{% endblock content %}
```

- [ ] **Step 8: Run all catalog tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests --settings pipes.settings.local
```

Expected: `Ran 40 tests` — OK (33 from Task 1 + 7 new)

- [ ] **Step 9: Commit**

```bash
git add pipes/catalog/views/CatalogDatasetDetailView.py \
        pipes/catalog/views/CatalogDatasetDeleteView.py \
        pipes/catalog/views/__init__.py \
        pipes/catalog/urls.py \
        pipes/catalog/templates/catalog-dataset-detail.html \
        pipes/catalog/tests/test_catalog_dataset_detail_view.py
git commit -m "feat: add CatalogDatasetDetailView and CatalogDatasetDeleteView"
```

---

## Self-Review

**Spec coverage:**

| Spec requirement | Task |
|---|---|
| `CatalogModelDetailView` — full page, `LoginRequiredMixin`, visibility guard | Task 1 |
| `CatalogModelDeleteView` — Admin only, POST, entity.delete(), redirect | Task 1 |
| `catalog_model_delete` URL at `/catalog/models/<pk>/delete/` | Task 1 |
| Left col: header (avatar+name+badge), overview, details, requirements, other | Task 1 template |
| Right col: Sources, Collaborators, Record Info with delete button | Task 1 template |
| `CatalogDatasetDetailView` — full page, LoginRequiredMixin, visibility guard | Task 2 |
| `CatalogDatasetDeleteView` — Admin only, POST, entity.delete(), redirect | Task 2 |
| `catalog_dataset_delete` URL at `/catalog/datasets/<pk>/delete/` | Task 2 |
| Left col: header, overview, details, coverage, location, temporal/spatial, source code, schema_info, other | Task 2 template |
| Right col: Sources, Collaborators, Record Info with delete button | Task 2 template |
| Tests: 200/404/403/302 for detail + delete, context keys | Tasks 1+2 |
| Cards on list pages already link to detail — no list template changes needed | n/a |

No gaps. No placeholders.
