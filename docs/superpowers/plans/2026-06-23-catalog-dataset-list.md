# Catalog Dataset List Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `CatalogDatasetListView` at `/catalog/datasets/` — a direct mirror of `CatalogModelListView` for catalog datasets, with a `?format=` filter by `data_format`.

**Architecture:** Single task — all files are parallel to the model list implementation with dataset-specific differences. No shared infrastructure needs changing; `get_visible_entries` in `pipes/catalog/utils.py` already supports `catalog_dataset` kind.

**Tech Stack:** Django 6, Bootstrap 5, Font Awesome, Django template language, `catalog.css` (no new CSS needed — all required classes already exist).

## Global Constraints

- Run tests with: `docker compose exec app python manage.py test <test-path> --settings pipes.settings.local`
- Django app label: `pipes.catalog`
- Templates live in `pipes/catalog/templates/`
- No new CSS — reuse all existing `.catalog-*` classes from `catalog.css`
- URL names: `catalog_dataset_list`, `catalog_dataset_detail`
- Entity kind: `catalog_dataset`
- No `LoginRequiredMixin` — anonymous users see public entries
- Filter GET param: `?format=` (not `?type=`)
- Context keys: `entries`, `all_formats`, `active_format`, `total_count`, `filtered_count`
- Avatar: green `.catalog-entry-avatar.avatar-dataset` color (`#7DA544`), `fa-database` icon
- Card style: no border-radius (sharp corners), hover lift — same `.catalog-model-card` class
- Layout: `container-fluid` > `m-3` > filter bar > card grid (no sidebar layout)

---

## File Map

| File | Action | Purpose |
|------|--------|---------|
| `pipes/catalog/views/CatalogDatasetListView.py` | Create | List view with `?format=` filter |
| `pipes/catalog/views/CatalogDatasetDetailView.py` | Create | Stub detail view |
| `pipes/catalog/views/__init__.py` | Modify | Export new views |
| `pipes/catalog/urls.py` | Modify | Add `catalog/datasets/` and `catalog/datasets/<int:pk>/` routes |
| `pipes/catalog/templates/catalog-dataset-list.html` | Create | Card grid + filter bar template |
| `pipes/catalog/templates/catalog-left-sidebar.html` | Modify | Wire "Datasets" link, remove `disabled` |
| `pipes/catalog/tests/test_catalog_dataset_list_view.py` | Create | Tests |

---

### Task 1: All files — view, urls, template, sidebar, tests

This is a single task because all files are a direct mirror and can only be meaningfully reviewed together.

**Files:**
- Create: `pipes/catalog/views/CatalogDatasetListView.py`
- Create: `pipes/catalog/views/CatalogDatasetDetailView.py`
- Modify: `pipes/catalog/views/__init__.py`
- Modify: `pipes/catalog/urls.py`
- Create: `pipes/catalog/templates/catalog-dataset-list.html`
- Modify: `pipes/catalog/templates/catalog-left-sidebar.html`
- Create: `pipes/catalog/tests/test_catalog_dataset_list_view.py`

**Interfaces:**
- Consumes: `get_visible_entries(user, kind)` from `pipes.catalog.utils` — already exists
- Produces:
  - `CatalogDatasetListView` at `GET /catalog/datasets/?format=<optional>` → name `catalog_dataset_list`; context: `entries` (list), `all_formats` (list[str]), `active_format` (str|None), `total_count` (int), `filtered_count` (int)
  - `CatalogDatasetDetailView` at `GET /catalog/datasets/<int:pk>/` → name `catalog_dataset_detail`; redirects to `catalog_dataset_list`

- [ ] **Step 1: Write failing tests**

Create `pipes/catalog/tests/test_catalog_dataset_list_view.py`:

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


def make_catalog_dataset(name, data_format='parquet', is_public=True, user=None):
    e = Entity.objects.create(family='default', kind='catalog_dataset', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name,
            'version': '1.0.0',
            'description': f'Description of {name}',
            'data_format': data_format,
            'location': {},
        },
    )
    entry = CatalogEntry.objects.create(
        entity=e, entity_version=ev, catalog_version=1,
        is_public=is_public, published_by=user,
    )
    return e, ev, entry


class CatalogDatasetListViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.url = reverse('catalog_dataset_list')
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_page_loads_anonymous(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_page_loads_authenticated(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_anonymous_sees_only_public_entries(self):
        _, _, pub = make_catalog_dataset('pub_ds', is_public=True)
        _, _, priv = make_catalog_dataset('priv_ds', is_public=False)
        response = self.client.get(self.url)
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(pub.pk, pks)
        self.assertNotIn(priv.pk, pks)

    def test_context_has_required_keys(self):
        make_catalog_dataset('d1', data_format='parquet', is_public=True)
        response = self.client.get(self.url)
        self.assertIn('entries', response.context)
        self.assertIn('all_formats', response.context)
        self.assertIn('active_format', response.context)
        self.assertIn('total_count', response.context)
        self.assertIn('filtered_count', response.context)

    def test_all_formats_contains_unique_formats(self):
        make_catalog_dataset('d1', data_format='parquet', is_public=True)
        make_catalog_dataset('d2', data_format='csv', is_public=True)
        make_catalog_dataset('d3', data_format='parquet', is_public=True)
        response = self.client.get(self.url)
        self.assertEqual(sorted(response.context['all_formats']), ['csv', 'parquet'])

    def test_format_filter_returns_only_matching_entries(self):
        _, _, pq = make_catalog_dataset('d1', data_format='parquet', is_public=True)
        _, _, csv = make_catalog_dataset('d2', data_format='csv', is_public=True)
        response = self.client.get(self.url + '?format=parquet')
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(pq.pk, pks)
        self.assertNotIn(csv.pk, pks)
        self.assertEqual(response.context['active_format'], 'parquet')

    def test_filtered_count_vs_total_count(self):
        make_catalog_dataset('d1', data_format='parquet', is_public=True)
        make_catalog_dataset('d2', data_format='csv', is_public=True)
        response = self.client.get(self.url + '?format=parquet')
        self.assertEqual(response.context['total_count'], 2)
        self.assertEqual(response.context['filtered_count'], 1)

    def test_no_format_filter_returns_all(self):
        make_catalog_dataset('d1', data_format='parquet', is_public=True)
        make_catalog_dataset('d2', data_format='csv', is_public=True)
        response = self.client.get(self.url)
        self.assertEqual(response.context['active_format'], None)
        self.assertEqual(response.context['filtered_count'], 2)

    def test_private_entry_visible_to_owner(self):
        e, ev, entry = make_catalog_dataset('private_ds', is_public=False, user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [e_.pk for e_ in response.context['entries']]
        self.assertIn(entry.pk, pks)

    def test_entries_ordered_alphabetically(self):
        make_catalog_dataset('zebra', is_public=True)
        make_catalog_dataset('apple', is_public=True)
        response = self.client.get(self.url)
        names = [e.entity_version.metadata['name'] for e in response.context['entries']]
        self.assertEqual(names, sorted(names))
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_dataset_list_view --settings pipes.settings.local
```

Expected: `NoReverseMatch: 'catalog_dataset_list'`

- [ ] **Step 3: Create `pipes/catalog/views/CatalogDatasetListView.py`**

```python
from django.views.generic import TemplateView

from pipes.catalog.utils import get_visible_entries


class CatalogDatasetListView(TemplateView):
    template_name = "catalog-dataset-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        active_format = self.request.GET.get('format', '').strip() or None

        items = list(
            get_visible_entries(user, 'catalog_dataset').select_related('entity_version')
        )

        all_formats = sorted(set(
            e.entity_version.metadata.get('data_format', '')
            for e in items
            if e.entity_version.metadata.get('data_format', '')
        ))

        total_count = len(items)

        if active_format:
            entries = [e for e in items if e.entity_version.metadata.get('data_format') == active_format]
        else:
            entries = items

        entries = sorted(
            entries,
            key=lambda e: (e.entity_version.metadata.get('name') or '').lower()
        )

        context['entries'] = entries
        context['all_formats'] = all_formats
        context['active_format'] = active_format
        context['total_count'] = total_count
        context['filtered_count'] = len(entries)
        return context
```

- [ ] **Step 4: Create `pipes/catalog/views/CatalogDatasetDetailView.py`**

```python
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.catalog.utils import get_visible_entries


class CatalogDatasetDetailView(View):
    def get(self, request, pk, *args, **kwargs):
        get_object_or_404(get_visible_entries(request.user, 'catalog_dataset'), pk=pk)
        return redirect(reverse('catalog_dataset_list'))
```

- [ ] **Step 5: Update `pipes/catalog/views/__init__.py`**

```python
from .CatalogView import CatalogView
from .CatalogModelListView import CatalogModelListView
from .CatalogModelDetailView import CatalogModelDetailView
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
    CatalogDatasetListView,
    CatalogDatasetDetailView,
)

urlpatterns = [
    path('catalog/', CatalogView.as_view(), name='catalog'),
    path('catalog/models/', CatalogModelListView.as_view(), name='catalog_model_list'),
    path('catalog/models/<int:pk>/', CatalogModelDetailView.as_view(), name='catalog_model_detail'),
    path('catalog/datasets/', CatalogDatasetListView.as_view(), name='catalog_dataset_list'),
    path('catalog/datasets/<int:pk>/', CatalogDatasetDetailView.as_view(), name='catalog_dataset_detail'),
]
```

- [ ] **Step 7: Create `pipes/catalog/templates/catalog-dataset-list.html`**

```django
{% extends "base.html" %}
{% load static %}

{% block title %}Catalog Datasets | PIPES{% endblock title %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/catalog.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'catalog' %}">Catalog</a></li>
      <li class="breadcrumb-item active" aria-current="page">Datasets</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "catalog-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid">
  <div class="m-3">

    <div class="d-flex align-items-center justify-content-between mb-3">
      <div>
        <h1 class="h3 mb-1 fw-bold">Catalog Datasets</h1>
        <p class="text-muted small mb-0">
          {% if active_format %}
            {{ filtered_count }} dataset{{ filtered_count|pluralize }} matching <strong>{{ active_format }}</strong>
            &mdash; <a href="{% url 'catalog_dataset_list' %}">clear filter</a>
          {% else %}
            {{ total_count }} dataset{{ total_count|pluralize }} published
          {% endif %}
        </p>
      </div>
    </div>

    {# Filter bar — horizontal, above the grid #}
    {% if all_formats %}
    <div class="catalog-filter-bar mb-4">
      <span class="catalog-filter-bar-label">Filter by Format</span>
      <a href="{% url 'catalog_dataset_list' %}"
         class="catalog-filter-pill {% if not active_format %}active{% endif %}">
        All
      </a>
      {% for fmt_val in all_formats %}
        <a href="{% url 'catalog_dataset_list' %}?format={{ fmt_val|urlencode }}"
           class="catalog-filter-pill {% if active_format == fmt_val %}active{% endif %}">
          {{ fmt_val }}
        </a>
      {% endfor %}
    </div>
    {% endif %}

    {# Card grid #}
    <div class="catalog-card-grid">
      {% if entries %}
        {% for entry in entries %}
          {% with meta=entry.entity_version.metadata %}
          {% with fmt_val=meta.data_format|default:"" %}
          <a href="{% url 'catalog_dataset_detail' entry.pk %}" class="catalog-model-card">
            <div class="catalog-card-avatar" style="background:#7DA544;">
              <i class="fa-solid fa-database"></i>
            </div>
            <div>
              <div class="catalog-card-name">
                {{ meta.display_name|default:meta.name }}
              </div>
              {% if fmt_val %}
                <span class="catalog-type-badge mt-1
                  {% if fmt_val|lower == 'parquet' or fmt_val|lower == 'hdf5' %}badge-blue
                  {% elif fmt_val|lower == 'csv' or fmt_val|lower == 'tsv' %}badge-green
                  {% elif fmt_val|lower == 'netcdf' or fmt_val|lower == 'zarr' %}badge-orange
                  {% else %}badge-gray{% endif %}">
                  {{ fmt_val }}
                </span>
              {% endif %}
            </div>
            {% if meta.description %}
              <div class="catalog-card-description">{{ meta.description }}</div>
            {% endif %}
            {% if meta.version %}
              <div class="catalog-entry-meta">
                <i class="fa-solid fa-code-branch"></i> v{{ meta.version }}
              </div>
            {% endif %}
            {% if entry.is_public %}
              <span class="catalog-public-badge">Public</span>
            {% endif %}
          </a>
          {% endwith %}{% endwith %}
        {% endfor %}
      {% else %}
        <div class="catalog-empty-state">
          <i class="fa-solid fa-database" style="font-size:4rem; opacity:0.2;"></i>
          <p class="fw-semibold mt-3 mb-1">No catalog datasets found</p>
          <p class="small">
            {% if active_format %}
              No datasets match the format <strong>{{ active_format }}</strong>.
              <a href="{% url 'catalog_dataset_list' %}">View all datasets</a>
            {% else %}
              No catalog datasets have been published yet.
            {% endif %}
          </p>
        </div>
      {% endif %}
    </div>

  </div>
</div>
{% endblock content %}
```

- [ ] **Step 8: Update `pipes/catalog/templates/catalog-left-sidebar.html` — wire Datasets link**

Replace:
```html
      <a href="#" class="nav-link disabled" title="{{ kind_labels.dataset|default:'Datasets' }}" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-database"></i><span class="nav-label">{{ kind_labels.dataset|default:"Datasets" }}</span>
      </a>
```

With:
```html
      <a href="{% url 'catalog_dataset_list' %}" class="nav-link {% if request.resolver_match.url_name == 'catalog_dataset_list' or request.resolver_match.url_name == 'catalog_dataset_detail' %}active{% endif %}" title="{{ kind_labels.dataset|default:'Datasets' }}" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-database"></i><span class="nav-label">{{ kind_labels.dataset|default:"Datasets" }}</span>
      </a>
```

- [ ] **Step 9: Run all catalog tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests --settings pipes.settings.local
```

Expected: `Ran 26 tests` — OK (16 existing + 10 new)

- [ ] **Step 10: Collect static**

```bash
docker compose exec app python manage.py collectstatic --noinput --settings pipes.settings.local 2>&1 | tail -3
```

Expected: `0 static files copied … unmodified.` (no new CSS)

- [ ] **Step 11: Commit**

```bash
git add pipes/catalog/views/CatalogDatasetListView.py \
        pipes/catalog/views/CatalogDatasetDetailView.py \
        pipes/catalog/views/__init__.py \
        pipes/catalog/urls.py \
        pipes/catalog/templates/catalog-dataset-list.html \
        pipes/catalog/templates/catalog-left-sidebar.html \
        pipes/catalog/tests/test_catalog_dataset_list_view.py
git commit -m "feat: add CatalogDatasetListView with format filter + stub detail view"
```

---

## Self-Review

**Spec coverage:**

| Spec requirement | Step |
|---|---|
| `CatalogDatasetListView` at `/catalog/datasets/` | Steps 3, 6 |
| `catalog_dataset_list` URL name | Step 6 |
| `catalog_dataset_detail` stub with visibility guard | Steps 4, 6 |
| `?format=` filter on `data_format` | Step 3 |
| Context keys: `entries`, `all_formats`, `active_format`, `total_count`, `filtered_count` | Step 3 |
| Public/RBAC visibility | Step 3 (via `get_visible_entries`) |
| Alphabetical ordering | Step 3 |
| Single `list()` upfront — no repeated queryset evaluation | Step 3 |
| Template: breadcrumb `Catalog > Datasets` | Step 7 |
| Template: `container-fluid` > `m-3` layout | Step 7 |
| Template: filter bar "FILTER BY FORMAT" | Step 7 |
| Template: green avatar, `fa-database`, version display | Step 7 |
| Template: format badge color logic | Step 7 |
| Template: empty state (with/without filter) | Step 7 |
| Sidebar "Datasets" link wired, active state | Step 8 |
| "View all Datasets" link on catalog.html landing → stub `#` (no change needed) | n/a — landing already has `href="#"` for datasets |
| All 26 tests pass | Step 9 |

No gaps. No placeholders.
