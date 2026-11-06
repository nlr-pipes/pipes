# Catalog Item List/Grid Toggle Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a list/grid view toggle to the Model Catalog and Dataset Catalog listing pages, defaulting to grid (current behaviour).

**Architecture:** Add `view_mode` to both view context methods (one-liner reading `?view=` with default `'grid'`). Update both templates to render a toggle button pair in the header and conditionally show either the existing card grid or a new `k-table` list view based on `view_mode`. Filter bar and empty state are shared across both modes.

**Tech Stack:** Django, Bootstrap 5, Font Awesome.

## Global Constraints

- Default view: `'grid'` (preserves existing behaviour — list is opt-in via `?view=list`)
- `view_mode` validated: only `'list'` and `'grid'` are valid; anything else defaults to `'grid'`
- Toggle: `fa-table-cells` (grid) and `fa-list` (list); active = `btn-secondary`, inactive = `btn-outline-secondary`
- `btn-group btn-group-sm` for the toggle (icon-only compact controls — acceptable per CLAUDE.md)
- Filter pills must preserve `?view=` param alongside the existing filter param
- Run tests with `docker compose exec app python manage.py test <paths> --settings pipes.settings.local`
- Never use `.venv` or `pyenv`

---

## File Map

**Modified:**
- `pipes/catalog/views/CatalogModelListView.py` — add `view_mode` to context
- `pipes/catalog/views/CatalogDatasetListView.py` — add `view_mode` to context
- `pipes/catalog/templates/catalog-model-list.html` — toggle + list view
- `pipes/catalog/templates/catalog-dataset-list.html` — toggle + list view

---

### Task 1: Add `view_mode` to both views and update model template

**Files:**
- Modify: `pipes/catalog/views/CatalogModelListView.py`
- Modify: `pipes/catalog/views/CatalogDatasetListView.py`
- Modify: `pipes/catalog/templates/catalog-model-list.html`

**Interfaces:**
- Produces: `view_mode` context key (`'grid'`|`'list'`) in both views, consumed by templates

- [ ] **Step 1: Update `pipes/catalog/views/CatalogModelListView.py`**

Add `view_mode` to the context. Replace the entire file with:

```python
from django.views.generic import TemplateView

from pipes.catalog.utils import get_visible_catalog_items


class CatalogModelListView(TemplateView):
    template_name = "catalog-model-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        active_type = self.request.GET.get('type', '').strip() or None
        view_mode = self.request.GET.get('view', 'grid')
        if view_mode not in ('list', 'grid'):
            view_mode = 'grid'

        items = list(
            get_visible_catalog_items(user, 'catalog_model').select_related('entity_version')
        )

        all_types = sorted(set(
            e.entity_version.metadata.get('type', '')
            for e in items
            if e.entity_version.metadata.get('type', '')
        ))

        total_count = len(items)

        if active_type:
            entries = [e for e in items if e.entity_version.metadata.get('type') == active_type]
        else:
            entries = items

        entries = sorted(
            entries,
            key=lambda e: (e.entity_version.metadata.get('name') or '').lower()
        )

        context['entries'] = entries
        context['all_types'] = all_types
        context['active_type'] = active_type
        context['total_count'] = total_count
        context['filtered_count'] = len(entries)
        context['view_mode'] = view_mode
        return context
```

- [ ] **Step 2: Update `pipes/catalog/views/CatalogDatasetListView.py`**

```python
from django.views.generic import TemplateView

from pipes.catalog.utils import get_visible_catalog_items


class CatalogDatasetListView(TemplateView):
    template_name = "catalog-dataset-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        active_format = self.request.GET.get('format', '').strip() or None
        view_mode = self.request.GET.get('view', 'grid')
        if view_mode not in ('list', 'grid'):
            view_mode = 'grid'

        items = list(
            get_visible_catalog_items(user, 'catalog_dataset').select_related('entity_version')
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
        context['view_mode'] = view_mode
        return context
```

- [ ] **Step 3: Update `pipes/catalog/templates/catalog-model-list.html`**

Replace the entire file with:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}Model Catalog | PIPES{% endblock title %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/catalog.css' %}">
  <link rel="stylesheet" href="{% static 'css/myproject.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'catalog' %}">Catalog</a></li>
      <li class="breadcrumb-item active" aria-current="page">{{ kind_labels.catalog_model|default:"Models" }}</li>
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
        <h1 class="h3 mb-1 fw-bold">{{ kind_labels.catalog_model|default:"Models" }} Catalog</h1>
        <p class="text-muted small mb-0">
          {% if active_type %}
            {{ filtered_count }} model{{ filtered_count|pluralize }} matching <strong>{{ active_type }}</strong>
            &mdash; <a href="{% url 'catalog_model_list' %}">clear filter</a>
          {% else %}
            {{ total_count }} model{{ total_count|pluralize }} published
          {% endif %}
        </p>
      </div>
      <div class="btn-group btn-group-sm" role="group" aria-label="View mode">
        <a href="?{% if active_type %}type={{ active_type|urlencode }}&{% endif %}view=grid"
           class="btn {% if view_mode == 'grid' %}btn-secondary{% else %}btn-outline-secondary{% endif %}"
           title="Grid view">
          <i class="fa-solid fa-table-cells"></i>
        </a>
        <a href="?{% if active_type %}type={{ active_type|urlencode }}&{% endif %}view=list"
           class="btn {% if view_mode == 'list' %}btn-secondary{% else %}btn-outline-secondary{% endif %}"
           title="List view">
          <i class="fa-solid fa-list"></i>
        </a>
      </div>
    </div>

    {# Filter bar #}
    {% if all_types %}
    <div class="catalog-filter-bar mb-4">
      <span class="catalog-filter-bar-label">Filter by Type</span>
      <a href="{% url 'catalog_model_list' %}?view={{ view_mode }}"
         class="catalog-filter-pill {% if not active_type %}active{% endif %}">
        All
      </a>
      {% for type_val in all_types %}
        <a href="{% url 'catalog_model_list' %}?type={{ type_val|urlencode }}&view={{ view_mode }}"
           class="catalog-filter-pill {% if active_type == type_val %}active{% endif %}">
          {{ type_val }}
        </a>
      {% endfor %}
    </div>
    {% endif %}

    {% if entries %}

      {% if view_mode == 'list' %}
      {# List view #}
      <div class="table-responsive">
        <table class="table k-table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Type</th>
              <th>Description</th>
              <th>Created</th>
            </tr>
          </thead>
          <tbody>
            {% for entry in entries %}
            {% with meta=entry.entity_version.metadata %}
            {% with type_val=meta.type|default:"" %}
            <tr>
              <td>
                <a href="{% url 'catalog_model_detail' entry.pk %}">{{ meta.display_name|default:meta.name }}</a>
              </td>
              <td>
                {% if type_val %}
                  <span class="catalog-type-badge
                    {% if 'capacity' in type_val|lower %}badge-blue
                    {% elif 'demand' in type_val|lower or 'load' in type_val|lower %}badge-green
                    {% elif 'production' in type_val|lower or 'cost' in type_val|lower %}badge-orange
                    {% else %}badge-gray{% endif %}">
                    {{ type_val }}
                  </span>
                {% else %}—{% endif %}
              </td>
              <td class="text-muted">{{ meta.description|default:"—"|truncatechars:80 }}</td>
              <td class="text-muted">{{ entry.created_at|date:"Y-m-d" }}</td>
            </tr>
            {% endwith %}{% endwith %}
            {% endfor %}
          </tbody>
        </table>
      </div>

      {% else %}
      {# Grid view (default) #}
      <div class="catalog-card-grid">
        {% for entry in entries %}
          {% with meta=entry.entity_version.metadata %}
          {% with type_val=meta.type|default:"" %}
          <a href="{% url 'catalog_model_detail' entry.pk %}" class="catalog-model-card">
            <div class="catalog-card-avatar">
              <i class="fa-solid fa-cube"></i>
            </div>
            <div>
              <div class="catalog-card-name">
                {{ meta.display_name|default:meta.name }}
              </div>
              {% if type_val %}
                <span class="catalog-type-badge mt-1
                  {% if 'capacity' in type_val|lower %}badge-blue
                  {% elif 'demand' in type_val|lower or 'load' in type_val|lower %}badge-green
                  {% elif 'production' in type_val|lower or 'cost' in type_val|lower %}badge-orange
                  {% else %}badge-gray{% endif %}">
                  {{ type_val }}
                </span>
              {% endif %}
            </div>
            {% if meta.description %}
              <div class="catalog-card-description">{{ meta.description }}</div>
            {% endif %}
          </a>
          {% endwith %}{% endwith %}
        {% endfor %}
      </div>
      {% endif %}

    {% else %}
      <div class="catalog-empty-state">
        <i class="fa-solid fa-cube" style="font-size:4rem; opacity:0.2;"></i>
        <p class="fw-semibold mt-3 mb-1">No catalog {{ kind_labels.catalog_model|default:"models" }} found</p>
        <p class="small">
          {% if active_type %}
            No {{ kind_labels.catalog_model|default:"models" }} match the type <strong>{{ active_type }}</strong>.
            <a href="{% url 'catalog_model_list' %}">View all {{ kind_labels.catalog_model|default:"models" }}</a>
          {% else %}
            No catalog {{ kind_labels.catalog_model|default:"models" }} have been published yet.
          {% endif %}
        </p>
      </div>
    {% endif %}

  </div>
</div>
{% endblock content %}
```

- [ ] **Step 4: Run Django check**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local 2>&1 | grep -v treebeard
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 5: Run catalog tests**

```bash
docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local 2>&1 | tail -5
```

Expected: all tests pass.

- [ ] **Step 6: Commit**

```bash
git add pipes/catalog/views/CatalogModelListView.py pipes/catalog/views/CatalogDatasetListView.py pipes/catalog/templates/catalog-model-list.html
git commit -m "feat: add list/grid toggle to Model Catalog and Dataset Catalog listing pages (model template)"
```

---

### Task 2: Update dataset template

**Files:**
- Modify: `pipes/catalog/templates/catalog-dataset-list.html`

**Interfaces:**
- Consumes: `view_mode` (`'grid'`|`'list'`), `active_format`, `all_formats`, `entries` from `CatalogDatasetListView` (Task 1)

- [ ] **Step 1: Replace `pipes/catalog/templates/catalog-dataset-list.html`**

```html
{% extends "base.html" %}
{% load static %}

{% block title %}Dataset Catalog | PIPES{% endblock title %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/catalog.css' %}">
  <link rel="stylesheet" href="{% static 'css/myproject.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'catalog' %}">Catalog</a></li>
      <li class="breadcrumb-item active" aria-current="page">{{ kind_labels.catalog_dataset|default:"Datasets" }}</li>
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
        <h1 class="h3 mb-1 fw-bold">{{ kind_labels.catalog_dataset|default:"Datasets" }} Catalog</h1>
        <p class="text-muted small mb-0">
          {% if active_format %}
            {{ filtered_count }} dataset{{ filtered_count|pluralize }} matching <strong>{{ active_format }}</strong>
            &mdash; <a href="{% url 'catalog_dataset_list' %}">clear filter</a>
          {% else %}
            {{ total_count }} dataset{{ total_count|pluralize }} published
          {% endif %}
        </p>
      </div>
      <div class="btn-group btn-group-sm" role="group" aria-label="View mode">
        <a href="?{% if active_format %}format={{ active_format|urlencode }}&{% endif %}view=grid"
           class="btn {% if view_mode == 'grid' %}btn-secondary{% else %}btn-outline-secondary{% endif %}"
           title="Grid view">
          <i class="fa-solid fa-table-cells"></i>
        </a>
        <a href="?{% if active_format %}format={{ active_format|urlencode }}&{% endif %}view=list"
           class="btn {% if view_mode == 'list' %}btn-secondary{% else %}btn-outline-secondary{% endif %}"
           title="List view">
          <i class="fa-solid fa-list"></i>
        </a>
      </div>
    </div>

    {# Filter bar #}
    {% if all_formats %}
    <div class="catalog-filter-bar mb-4">
      <span class="catalog-filter-bar-label">Filter by Format</span>
      <a href="{% url 'catalog_dataset_list' %}?view={{ view_mode }}"
         class="catalog-filter-pill {% if not active_format %}active{% endif %}">
        All
      </a>
      {% for fmt_val in all_formats %}
        <a href="{% url 'catalog_dataset_list' %}?format={{ fmt_val|urlencode }}&view={{ view_mode }}"
           class="catalog-filter-pill {% if active_format == fmt_val %}active{% endif %}">
          {{ fmt_val }}
        </a>
      {% endfor %}
    </div>
    {% endif %}

    {% if entries %}

      {% if view_mode == 'list' %}
      {# List view #}
      <div class="table-responsive">
        <table class="table k-table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Format</th>
              <th>Description</th>
              <th>Version</th>
              <th>Created</th>
            </tr>
          </thead>
          <tbody>
            {% for entry in entries %}
            {% with meta=entry.entity_version.metadata %}
            {% with fmt_val=meta.data_format|default:"" %}
            <tr>
              <td>
                <a href="{% url 'catalog_dataset_detail' entry.pk %}">{{ meta.display_name|default:meta.name }}</a>
              </td>
              <td>
                {% if fmt_val %}
                  <span class="catalog-type-badge
                    {% if fmt_val|lower == 'parquet' or fmt_val|lower == 'hdf5' %}badge-blue
                    {% elif fmt_val|lower == 'csv' or fmt_val|lower == 'tsv' %}badge-green
                    {% elif fmt_val|lower == 'netcdf' or fmt_val|lower == 'zarr' %}badge-orange
                    {% else %}badge-gray{% endif %}">
                    {{ fmt_val }}
                  </span>
                {% else %}—{% endif %}
              </td>
              <td class="text-muted">{{ meta.description|default:"—"|truncatechars:80 }}</td>
              <td class="text-muted">{% if meta.version %}v{{ meta.version }}{% else %}—{% endif %}</td>
              <td class="text-muted">{{ entry.created_at|date:"Y-m-d" }}</td>
            </tr>
            {% endwith %}{% endwith %}
            {% endfor %}
          </tbody>
        </table>
      </div>

      {% else %}
      {# Grid view (default) #}
      <div class="catalog-card-grid">
        {% for entry in entries %}
          {% with meta=entry.entity_version.metadata %}
          {% with fmt_val=meta.data_format|default:"" %}
          <a href="{% url 'catalog_dataset_detail' entry.pk %}" class="catalog-model-card catalog-dataset-card">
            <div class="catalog-card-avatar">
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
          </a>
          {% endwith %}{% endwith %}
        {% endfor %}
      </div>
      {% endif %}

    {% else %}
      <div class="catalog-empty-state">
        <i class="fa-solid fa-database" style="font-size:4rem; opacity:0.2;"></i>
        <p class="fw-semibold mt-3 mb-1">No catalog {{ kind_labels.catalog_dataset|default:"datasets" }} found</p>
        <p class="small">
          {% if active_format %}
            No {{ kind_labels.catalog_dataset|default:"datasets" }} match the format <strong>{{ active_format }}</strong>.
            <a href="{% url 'catalog_dataset_list' %}">View all {{ kind_labels.catalog_dataset|default:"datasets" }}</a>
          {% else %}
            No catalog {{ kind_labels.catalog_dataset|default:"datasets" }} have been published yet.
          {% endif %}
        </p>
      </div>
    {% endif %}

  </div>
</div>
{% endblock content %}
```

- [ ] **Step 2: Run Django check**

```bash
docker compose exec app python manage.py check --settings pipes.settings.local 2>&1 | grep -v treebeard
```

Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 3: Run catalog tests**

```bash
docker compose exec app python manage.py test pipes.catalog --settings pipes.settings.local 2>&1 | tail -5
```

Expected: all tests pass.

- [ ] **Step 4: Commit**

```bash
git add pipes/catalog/templates/catalog-dataset-list.html
git commit -m "feat: add list/grid toggle to Dataset Catalog listing page"
```
