# Catalog Model List Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `CatalogModelListView` at `/catalog/models/` — a landscape-style card grid of catalog model entries with a server-side type filter in the left column.

**Architecture:** Extract shared visibility logic into `pipes/catalog/utils.py`, build `CatalogModelListView` that reads `?type=` param and queries visible entries, render a responsive CSS grid of cards with a filter sidebar, add a stub `CatalogModelDetailView` so card links don't 404.

**Tech Stack:** Django 6, Bootstrap 5, Font Awesome, Django template language, catalog.css (no new JS frameworks).

## Global Constraints

- Run tests with: `docker compose exec app python manage.py test <test-path> --settings pipes.settings.local`
- Django app label: `pipes.catalog`
- Templates live in `pipes/catalog/templates/`
- Static CSS lives in `pipes/catalog/static/css/catalog.css` — no dependency on `myproject.css`
- Colors: blue `#0079C2`, green `#7DA544`, yellow `#FFC423`, orange `#EE9521`, dark-gray `#626D72`
- `border-radius: 6px` on cards (matches hero)
- Layout: NO `.container` or `.container-fluid` wrapper — match `myproject.html` pattern (`m-3` on direct children)
- URL names: `catalog_model_list`, `catalog_model_detail`
- Entity kind: `catalog_model`
- No `LoginRequiredMixin` — anonymous users see public entries

---

## File Map

| File | Action | Purpose |
|------|--------|---------|
| `pipes/catalog/utils.py` | Create | `get_visible_entries(user, kind)` shared visibility helper |
| `pipes/catalog/views/CatalogView.py` | Modify | Import `get_visible_entries` from utils, remove inline `_visible_entries` |
| `pipes/catalog/views/CatalogModelListView.py` | Create | List view with `?type=` filter |
| `pipes/catalog/views/CatalogModelDetailView.py` | Create | Stub detail view (redirects to list) |
| `pipes/catalog/views/__init__.py` | Modify | Export new views |
| `pipes/catalog/urls.py` | Modify | Add `catalog/models/` and `catalog/models/<int:pk>/` routes |
| `pipes/catalog/templates/catalog-model-list.html` | Create | Card grid + filter sidebar template |
| `pipes/catalog/templates/catalog-left-sidebar.html` | Modify | Wire "Models" link to `catalog_model_list`, remove `disabled` class |
| `pipes/catalog/static/css/catalog.css` | Modify | Add grid, card, filter sidebar, type badge styles |
| `pipes/catalog/tests/test_catalog_model_list_view.py` | Create | Tests for the list view |

---

### Task 1: Extract `get_visible_entries` into `pipes/catalog/utils.py`

**Files:**
- Create: `pipes/catalog/utils.py`
- Modify: `pipes/catalog/views/CatalogView.py`
- Test: `pipes/catalog/tests/test_catalog_view.py` (existing — must still pass)

**Interfaces:**
- Produces: `get_visible_entries(user, kind: str) -> QuerySet` — returns filtered `CatalogEntry` queryset; imported by `CatalogView` and `CatalogModelListView`

- [ ] **Step 1: Create `pipes/catalog/utils.py`**

```python
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from pipes.catalog.models import CatalogEntry
from pipes.domain.models import Entity


def get_visible_entries(user, kind):
    """Return CatalogEntry queryset visible to user for the given entity kind."""
    public_q = Q(entity__kind=kind, is_public=True)

    if not user.is_authenticated:
        return CatalogEntry.objects.filter(public_q)

    if user.is_superuser:
        return CatalogEntry.objects.filter(entity__kind=kind)

    from pipes.access.models import GroupResourceBinding, UserResourceBinding
    ct = ContentType.objects.get_for_model(Entity)
    direct_ids = UserResourceBinding.objects.filter(
        user=user, content_type=ct,
    ).values_list('object_id', flat=True)
    group_ids = GroupResourceBinding.objects.filter(
        content_type=ct,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)

    private_q = Q(entity__kind=kind, is_public=False) & (
        Q(entity__pk__in=direct_ids) | Q(entity__pk__in=group_ids)
    )
    return CatalogEntry.objects.filter(public_q | private_q).distinct()
```

- [ ] **Step 2: Update `pipes/catalog/views/CatalogView.py` to use the helper**

Replace the entire file with:

```python
from django.views.generic import TemplateView

from pipes.catalog.utils import get_visible_entries


class CatalogView(TemplateView):
    template_name = "catalog.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user

        model_qs = get_visible_entries(user, 'catalog_model')
        dataset_qs = get_visible_entries(user, 'catalog_dataset')

        context['recent_catalog_models'] = (
            model_qs.select_related('entity_version').order_by('-published_at')[:5]
        )
        context['recent_catalog_datasets'] = (
            dataset_qs.select_related('entity_version').order_by('-published_at')[:5]
        )
        context['total_models'] = model_qs.count()
        context['total_datasets'] = dataset_qs.count()
        context['total_entries'] = context['total_models'] + context['total_datasets']
        return context
```

- [ ] **Step 3: Run existing catalog view tests to confirm refactor didn't break anything**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_view --settings pipes.settings.local
```

Expected: `Ran 6 tests` — OK

- [ ] **Step 4: Commit**

```bash
git add pipes/catalog/utils.py pipes/catalog/views/CatalogView.py
git commit -m "refactor: extract get_visible_entries into catalog/utils.py"
```

---

### Task 2: `CatalogModelListView` + URL + stub detail view + tests

**Files:**
- Create: `pipes/catalog/views/CatalogModelListView.py`
- Create: `pipes/catalog/views/CatalogModelDetailView.py`
- Modify: `pipes/catalog/views/__init__.py`
- Modify: `pipes/catalog/urls.py`
- Create: `pipes/catalog/tests/test_catalog_model_list_view.py`

**Interfaces:**
- Consumes: `get_visible_entries(user, kind)` from `pipes.catalog.utils` (Task 1)
- Produces:
  - `CatalogModelListView` at `GET /catalog/models/?type=<optional>` → name `catalog_model_list`; context keys: `entries` (queryset), `all_types` (list[str]), `active_type` (str|None), `total_count` (int), `filtered_count` (int)
  - `CatalogModelDetailView` at `GET /catalog/models/<int:pk>/` → name `catalog_model_detail`; redirects to `catalog_model_list` (stub)

- [ ] **Step 1: Write failing tests**

Create `pipes/catalog/tests/test_catalog_model_list_view.py`:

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


def make_catalog_model(name, type_val='Capacity Expansion', is_public=True, user=None):
    e = Entity.objects.create(family='default', kind='catalog_model', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name,
            'catalog_schema': 'default_catalog_model',
            'type': type_val,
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


class CatalogModelListViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.url = reverse('catalog_model_list')
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_page_loads_anonymous(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_page_loads_authenticated(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_anonymous_sees_only_public_entries(self):
        _, _, pub = make_catalog_model('pub_model', is_public=True)
        _, _, priv = make_catalog_model('priv_model', is_public=False)
        response = self.client.get(self.url)
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(pub.pk, pks)
        self.assertNotIn(priv.pk, pks)

    def test_context_has_required_keys(self):
        make_catalog_model('m1', type_val='Capacity Expansion', is_public=True)
        make_catalog_model('m2', type_val='Production Cost', is_public=True)
        response = self.client.get(self.url)
        self.assertIn('entries', response.context)
        self.assertIn('all_types', response.context)
        self.assertIn('active_type', response.context)
        self.assertIn('total_count', response.context)
        self.assertIn('filtered_count', response.context)

    def test_all_types_contains_unique_types(self):
        make_catalog_model('m1', type_val='Capacity Expansion', is_public=True)
        make_catalog_model('m2', type_val='Production Cost', is_public=True)
        make_catalog_model('m3', type_val='Capacity Expansion', is_public=True)
        response = self.client.get(self.url)
        self.assertEqual(sorted(response.context['all_types']),
                         ['Capacity Expansion', 'Production Cost'])

    def test_type_filter_returns_only_matching_entries(self):
        _, _, cap = make_catalog_model('m1', type_val='Capacity Expansion', is_public=True)
        _, _, prod = make_catalog_model('m2', type_val='Production Cost', is_public=True)
        response = self.client.get(self.url + '?type=Capacity+Expansion')
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(cap.pk, pks)
        self.assertNotIn(prod.pk, pks)
        self.assertEqual(response.context['active_type'], 'Capacity Expansion')

    def test_filtered_count_vs_total_count(self):
        make_catalog_model('m1', type_val='Capacity Expansion', is_public=True)
        make_catalog_model('m2', type_val='Production Cost', is_public=True)
        response = self.client.get(self.url + '?type=Capacity+Expansion')
        self.assertEqual(response.context['total_count'], 2)
        self.assertEqual(response.context['filtered_count'], 1)

    def test_no_type_filter_returns_all(self):
        make_catalog_model('m1', type_val='Capacity Expansion', is_public=True)
        make_catalog_model('m2', type_val='Production Cost', is_public=True)
        response = self.client.get(self.url)
        self.assertEqual(response.context['active_type'], None)
        self.assertEqual(response.context['filtered_count'], 2)

    def test_private_entry_visible_to_owner(self):
        e, ev, entry = make_catalog_model('private_m', is_public=False, user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [e_.pk for e_ in response.context['entries']]
        self.assertIn(entry.pk, pks)

    def test_entries_ordered_alphabetically(self):
        make_catalog_model('zebra', is_public=True)
        make_catalog_model('apple', is_public=True)
        response = self.client.get(self.url)
        names = [e.entity_version.metadata['name'] for e in response.context['entries']]
        self.assertEqual(names, sorted(names))
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_model_list_view --settings pipes.settings.local
```

Expected: errors — `NoReverseMatch: 'catalog_model_list'`

- [ ] **Step 3: Create `pipes/catalog/views/CatalogModelListView.py`**

```python
from django.views.generic import TemplateView

from pipes.catalog.utils import get_visible_entries


class CatalogModelListView(TemplateView):
    template_name = "catalog-model-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        active_type = self.request.GET.get('type', '').strip() or None

        qs = get_visible_entries(user, 'catalog_model').select_related('entity_version')

        all_types = sorted(set(
            entry.entity_version.metadata.get('type', '')
            for entry in qs
            if entry.entity_version.metadata.get('type', '')
        ))

        total_count = qs.count()

        if active_type:
            entries = [e for e in qs if e.entity_version.metadata.get('type') == active_type]
        else:
            entries = list(qs)

        entries.sort(key=lambda e: (e.entity_version.metadata.get('name') or e.entity_version.metadata.get('name', '')).lower())

        context['entries'] = entries
        context['all_types'] = all_types
        context['active_type'] = active_type
        context['total_count'] = total_count
        context['filtered_count'] = len(entries)
        return context
```

- [ ] **Step 4: Create stub `pipes/catalog/views/CatalogModelDetailView.py`**

```python
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.catalog.models import CatalogEntry


class CatalogModelDetailView(View):
    def get(self, request, pk, *args, **kwargs):
        get_object_or_404(CatalogEntry, pk=pk, entity__kind='catalog_model')
        return redirect(reverse('catalog_model_list'))
```

- [ ] **Step 5: Update `pipes/catalog/views/__init__.py`**

```python
from .CatalogView import CatalogView
from .CatalogModelListView import CatalogModelListView
from .CatalogModelDetailView import CatalogModelDetailView
```

- [ ] **Step 6: Update `pipes/catalog/urls.py`**

```python
from django.urls import path

from .views import CatalogView, CatalogModelListView, CatalogModelDetailView

urlpatterns = [
    path('catalog/', CatalogView.as_view(), name='catalog'),
    path('catalog/models/', CatalogModelListView.as_view(), name='catalog_model_list'),
    path('catalog/models/<int:pk>/', CatalogModelDetailView.as_view(), name='catalog_model_detail'),
]
```

- [ ] **Step 7: Create minimal stub template `pipes/catalog/templates/catalog-model-list.html`** (just enough to let the view render — full template in Task 3)

```django
{% extends "base.html" %}
{% block content %}Models list stub{% endblock %}
```

- [ ] **Step 8: Run tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_model_list_view --settings pipes.settings.local
```

Expected: `Ran 9 tests` — OK

- [ ] **Step 9: Commit**

```bash
git add pipes/catalog/utils.py pipes/catalog/views/CatalogModelListView.py pipes/catalog/views/CatalogModelDetailView.py pipes/catalog/views/__init__.py pipes/catalog/urls.py pipes/catalog/templates/catalog-model-list.html pipes/catalog/tests/test_catalog_model_list_view.py
git commit -m "feat: add CatalogModelListView with type filter + stub detail view"
```

---

### Task 3: CSS additions to `catalog.css`

**Files:**
- Modify: `pipes/catalog/static/css/catalog.css`

**Interfaces:**
- Produces CSS classes consumed by Task 4's template:
  - `.catalog-list-layout` — outer flex wrapper (filter sidebar + card grid)
  - `.catalog-filter-sidebar` — left column ~220px fixed width
  - `.catalog-filter-title` — "Filter by Type" heading
  - `.catalog-filter-link` — type filter link
  - `.catalog-filter-link.active` — active/selected type
  - `.catalog-card-grid` — CSS grid container
  - `.catalog-model-card` — individual card `<a>` element
  - `.catalog-model-card:hover` — hover lift effect
  - `.catalog-card-avatar` — icon square (blue, 48px)
  - `.catalog-card-name` — model name text
  - `.catalog-card-description` — 2-line clamped description
  - `.catalog-type-badge` — base pill style
  - `.badge-blue`, `.badge-green`, `.badge-orange`, `.badge-gray` — type color variants

- [ ] **Step 1: Append to `pipes/catalog/static/css/catalog.css`**

```css
/* ── Catalog Model List ──────────────────────────────── */

.catalog-list-layout {
    display: flex;
    gap: 2rem;
    align-items: flex-start;
}

/* Filter sidebar */
.catalog-filter-sidebar {
    width: 210px;
    flex-shrink: 0;
}

.catalog-filter-title {
    font-size: 0.75rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #6c757d;
    margin-bottom: 0.75rem;
}

.catalog-filter-link {
    display: block;
    padding: 0.35rem 0.75rem;
    border-radius: 6px;
    font-size: 0.875rem;
    color: #495057;
    text-decoration: none;
    margin-bottom: 0.2rem;
    transition: background 0.1s;
}

.catalog-filter-link:hover {
    background: #e9ecef;
    color: #212529;
    text-decoration: none;
}

.catalog-filter-link.active {
    background: #0079C2;
    color: white;
    font-weight: 600;
}

.catalog-filter-link.active:hover {
    background: #005f99;
    color: white;
}

/* Card grid */
.catalog-card-grid {
    flex: 1;
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
    gap: 1.25rem;
    align-content: start;
}

/* Individual model card */
.catalog-model-card {
    background: white;
    border: 1px solid #dee2e6;
    border-radius: 6px;
    padding: 1.25rem;
    text-decoration: none;
    color: inherit;
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.06);
    transition: transform 0.15s ease, box-shadow 0.15s ease;
}

.catalog-model-card:hover {
    transform: translateY(-2px);
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12);
    text-decoration: none;
    color: inherit;
}

.catalog-card-avatar {
    width: 48px;
    height: 48px;
    border-radius: 8px;
    background: #0079C2;
    display: flex;
    align-items: center;
    justify-content: center;
    color: white;
    font-size: 1.25rem;
    flex-shrink: 0;
}

.catalog-card-name {
    font-weight: 600;
    font-size: 0.9375rem;
    color: #212529;
    line-height: 1.3;
}

.catalog-card-description {
    font-size: 0.8125rem;
    color: #6c757d;
    line-height: 1.5;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
}

/* Type badges */
.catalog-type-badge {
    display: inline-block;
    font-size: 0.7rem;
    font-weight: 600;
    padding: 0.2rem 0.5rem;
    border-radius: 4px;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    white-space: nowrap;
}

.badge-blue   { background: #d0e9f7; color: #004f80; }
.badge-green  { background: #dff0d0; color: #3a6018; }
.badge-orange { background: #fde8cc; color: #7a3d00; }
.badge-gray   { background: #e2e6ea; color: #3d4349; }

/* Empty state */
.catalog-empty-state {
    grid-column: 1 / -1;
    text-align: center;
    padding: 4rem 2rem;
    color: #6c757d;
}

/* Responsive */
@media (max-width: 768px) {
    .catalog-list-layout {
        flex-direction: column;
    }
    .catalog-filter-sidebar {
        width: 100%;
    }
}
```

- [ ] **Step 2: Re-collect static**

```bash
docker compose exec app python manage.py collectstatic --noinput --settings pipes.settings.local 2>&1 | tail -3
```

Expected: `1 static file copied …`

- [ ] **Step 3: Commit**

```bash
git add pipes/catalog/static/css/catalog.css
git commit -m "feat: add catalog model list grid and card CSS"
```

---

### Task 4: Full `catalog-model-list.html` template + sidebar wire-up

**Files:**
- Modify: `pipes/catalog/templates/catalog-model-list.html` (replace stub from Task 2)
- Modify: `pipes/catalog/templates/catalog-left-sidebar.html`

**Interfaces:**
- Consumes: context keys from Task 2 (`entries`, `all_types`, `active_type`, `total_count`, `filtered_count`); CSS classes from Task 3
- Each `entry` has: `entry.pk`, `entry.entity_version.metadata` (dict with keys `name`, `display_name`, `type`, `description`), `entry.is_public`

- [ ] **Step 1: Replace `pipes/catalog/templates/catalog-model-list.html`**

```django
{% extends "base.html" %}
{% load static %}

{% block title %}Catalog Models | PIPES{% endblock title %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/catalog.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'catalog' %}">Catalog</a></li>
      <li class="breadcrumb-item active" aria-current="page">Models</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "catalog-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
  <div class="m-3">

    <div class="d-flex align-items-center justify-content-between mb-4">
      <div>
        <h1 class="h3 mb-1 fw-bold">Catalog Models</h1>
        <p class="text-muted small mb-0">
          {% if active_type %}
            {{ filtered_count }} model{{ filtered_count|pluralize }} matching <strong>{{ active_type }}</strong>
            &mdash; <a href="{% url 'catalog_model_list' %}">clear filter</a>
          {% else %}
            {{ total_count }} model{{ total_count|pluralize }} published
          {% endif %}
        </p>
      </div>
    </div>

    <div class="catalog-list-layout">

      {# Filter sidebar #}
      <div class="catalog-filter-sidebar">
        <div class="catalog-filter-title">Filter by Type</div>
        <a href="{% url 'catalog_model_list' %}"
           class="catalog-filter-link {% if not active_type %}active{% endif %}">
          All
        </a>
        {% for type_val in all_types %}
          <a href="{% url 'catalog_model_list' %}?type={{ type_val|urlencode }}"
             class="catalog-filter-link {% if active_type == type_val %}active{% endif %}">
            {{ type_val }}
          </a>
        {% endfor %}
      </div>

      {# Card grid #}
      <div class="catalog-card-grid">
        {% if entries %}
          {% for entry in entries %}
            {% with meta=entry.entity_version.metadata %}
            {% with type_val=meta.type|default:"" %}
            {% with badge_class=type_val|lower %}
            <a href="{% url 'catalog_model_detail' entry.pk %}" class="catalog-model-card">
              <div class="catalog-card-avatar">
                <i class="fa-solid fa-cubes"></i>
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
              {% if entry.is_public %}
                <span class="catalog-public-badge">Public</span>
              {% endif %}
            </a>
            {% endwith %}{% endwith %}{% endwith %}
          {% endfor %}
        {% else %}
          <div class="catalog-empty-state">
            <i class="fa-solid fa-cubes" style="font-size:4rem; opacity:0.2;"></i>
            <p class="fw-semibold mt-3 mb-1">No catalog models found</p>
            <p class="small">
              {% if active_type %}
                No models match the type <strong>{{ active_type }}</strong>.
                <a href="{% url 'catalog_model_list' %}">View all models</a>
              {% else %}
                No catalog models have been published yet.
              {% endif %}
            </p>
          </div>
        {% endif %}
      </div>

    </div>
  </div>
{% endblock content %}
```

- [ ] **Step 2: Update `pipes/catalog/templates/catalog-left-sidebar.html` — wire Models link**

Replace:
```html
      <a href="#" class="nav-link disabled" title="{{ kind_labels.model|default:'Models' }}" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-cubes"></i><span class="nav-label">{{ kind_labels.model|default:"Models" }}</span>
      </a>
```

With:
```html
      <a href="{% url 'catalog_model_list' %}" class="nav-link {% if request.resolver_match.url_name == 'catalog_model_list' or request.resolver_match.url_name == 'catalog_model_detail' %}active{% endif %}" title="{{ kind_labels.model|default:'Models' }}" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-cubes"></i><span class="nav-label">{{ kind_labels.model|default:"Models" }}</span>
      </a>
```

- [ ] **Step 3: Run all catalog tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests --settings pipes.settings.local
```

Expected: `Ran 15 tests` — OK

- [ ] **Step 4: Collect static**

```bash
docker compose exec app python manage.py collectstatic --noinput --settings pipes.settings.local 2>&1 | tail -3
```

- [ ] **Step 5: Commit**

```bash
git add pipes/catalog/templates/catalog-model-list.html pipes/catalog/templates/catalog-left-sidebar.html
git commit -m "feat: implement catalog model list template and wire sidebar Models link"
```

---

## Self-Review

**Spec coverage:**

| Spec requirement | Task |
|---|---|
| `get_visible_entries` extracted to `utils.py` | Task 1 |
| `CatalogView` updated to use helper | Task 1 |
| `CatalogModelListView` at `/catalog/models/` | Task 2 |
| `catalog_model_list` URL name | Task 2 |
| `catalog_model_detail` stub | Task 2 |
| Context: `entries`, `all_types`, `active_type`, `total_count`, `filtered_count` | Task 2 |
| Public/RBAC visibility (same as CatalogView) | Task 2 |
| Alphabetical ordering by name | Task 2 |
| Grid CSS + card styles + filter sidebar styles | Task 3 |
| `border-radius: 6px` on cards | Task 3 |
| Hover lift effect | Task 3 |
| Type badge color variants | Task 3 |
| 2-line description clamp | Task 3 |
| Full template with breadcrumb, left sidebar, no right sidebar | Task 4 |
| Filter sidebar with All + type links, active highlight | Task 4 |
| Card: avatar, display_name/name, type badge, description | Task 4 |
| Empty state (no entries, no match) | Task 4 |
| Sidebar Models link wired + active state | Task 4 |
| `m-3` layout (no container wrapper) | Task 4 |

All requirements covered. No TBDs or placeholders.
