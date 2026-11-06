# Catalog Landing Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the `/catalog/` landing page as a dashboard summary with hero stats and two recent-entry panels for catalog models and datasets.

**Architecture:** Add `is_public` to `CatalogEntry`, upgrade `CatalogView` to query visible entries (public to all, private via RBAC), and build the full `catalog.html` template with its own `catalog.css`. No new URL or app registration needed — the stub view and URL already exist.

**Tech Stack:** Django 6, Django ORM, Pydantic (schemas already defined), Bootstrap 5, Font Awesome, Django template language.

## Global Constraints

- Run all tests with: `docker compose exec app python manage.py test <test-path> --settings pipes.settings.local`
- Django app label: `pipes.catalog`
- Templates live in `pipes/catalog/templates/`
- Static CSS lives in `pipes/catalog/static/css/catalog.css` — do NOT import or copy from `myproject.css`
- Colors: blue `#0079C2`, green `#7DA544`, yellow `#FFC423`
- Layout: use `.container-fluid` inside `.main-content`
- Button size rule: no `btn-sm` on primary/nav buttons; `btn-sm` only for in-panel "View all" compact buttons
- Entity kinds for catalog: `catalog_model`, `catalog_dataset`

---

## File Map

| File | Action | Purpose |
|------|--------|---------|
| `pipes/catalog/models.py` | Modify | Add `is_public` BooleanField |
| `pipes/catalog/migrations/0002_catalogentry_is_public.py` | Create | DB migration for `is_public` |
| `pipes/catalog/views/CatalogView.py` | Modify | Full view logic: stats + recent entries + RBAC |
| `pipes/catalog/templates/catalog.html` | Modify | Hero + two-panel template |
| `pipes/catalog/static/css/catalog.css` | Create | All catalog-specific styles |
| `pipes/catalog/tests/__init__.py` | Create | Empty test package init |
| `pipes/catalog/tests/test_catalog_view.py` | Create | View tests |

---

### Task 1: Add `is_public` to `CatalogEntry` and write migration

**Files:**
- Modify: `pipes/catalog/models.py`
- Create: `pipes/catalog/migrations/0002_catalogentry_is_public.py`
- Create: `pipes/catalog/tests/__init__.py`
- Create: `pipes/catalog/tests/test_catalog_view.py` (scaffold only — one smoke test)

**Interfaces:**
- Produces: `CatalogEntry.is_public: BooleanField(default=False)` — used by Task 2

- [ ] **Step 1: Add `is_public` to the model**

Edit `pipes/catalog/models.py` — add the field after `note`:

```python
from django.contrib.auth.models import User
from django.db import models


class CatalogEntry(models.Model):
    entity = models.ForeignKey(
        'domain.Entity',
        on_delete=models.CASCADE,
        related_name='catalog_entries',
        verbose_name='Entity',
    )
    entity_version = models.ForeignKey(
        'domain.EntityVersion',
        on_delete=models.PROTECT,
        related_name='catalog_entries',
        verbose_name='Entity Version',
    )
    catalog_version = models.PositiveIntegerField(verbose_name='Catalog Version')
    published_at = models.DateTimeField(auto_now_add=True, verbose_name='Published At')
    published_by = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Published By',
    )
    note = models.TextField(blank=True, verbose_name='Note')
    is_public = models.BooleanField(default=False, verbose_name='Is Public')

    class Meta:
        verbose_name = 'Catalog Entry'
        verbose_name_plural = 'Catalog Entries'
        db_table = 'pipes_catalog_entries'
        unique_together = [('entity', 'catalog_version')]
        ordering = ['entity', '-catalog_version']

    def __str__(self):
        return f"{self.entity} (catalog v{self.catalog_version})"
```

- [ ] **Step 2: Create the migration file**

Create `pipes/catalog/migrations/0002_catalogentry_is_public.py`:

```python
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='catalogentry',
            name='is_public',
            field=models.BooleanField(default=False, verbose_name='Is Public'),
        ),
    ]
```

- [ ] **Step 3: Run migration inside Docker**

```bash
docker compose exec app python manage.py migrate catalog --settings pipes.settings.local
```

Expected output: `Applying catalog.0002_catalogentry_is_public... OK`

- [ ] **Step 4: Create test package and scaffold test file**

Create `pipes/catalog/tests/__init__.py` (empty).

Create `pipes/catalog/tests/test_catalog_view.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.catalog.models import CatalogEntry
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog_entity(kind, name, user=None):
    e = Entity.objects.create(family='default', kind=kind, name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'type': 'Test Type', 'description': 'desc',
                  'version': '1.0', 'location': {}},
    )
    return e, ev


def make_entry(entity, entity_version, catalog_version=1, is_public=False, user=None):
    return CatalogEntry.objects.create(
        entity=entity,
        entity_version=entity_version,
        catalog_version=catalog_version,
        is_public=is_public,
        published_by=user,
    )


class CatalogViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.url = reverse('catalog')
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_page_loads_for_anonymous(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_page_loads_for_logged_in_user(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_anonymous_sees_only_public_entries(self):
        e, ev = make_catalog_entity('catalog_model', 'pub_model')
        pub = make_entry(e, ev, catalog_version=1, is_public=True)
        e2, ev2 = make_catalog_entity('catalog_model', 'priv_model')
        priv = make_entry(e2, ev2, catalog_version=1, is_public=False)

        response = self.client.get(self.url)
        pks = [entry.pk for entry in response.context['recent_catalog_models']]
        self.assertIn(pub.pk, pks)
        self.assertNotIn(priv.pk, pks)

    def test_user_sees_public_and_rbac_entries(self):
        # public model — visible
        e_pub, ev_pub = make_catalog_entity('catalog_model', 'pub')
        pub_entry = make_entry(e_pub, ev_pub, catalog_version=1, is_public=True)

        # private model bound to user directly — visible
        e_priv, ev_priv = make_catalog_entity('catalog_model', 'priv')
        priv_entry = make_entry(e_priv, ev_priv, catalog_version=1, is_public=False)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e_priv.pk, role=self.admin_role,
        )

        # private model with no binding — NOT visible
        e_hidden, ev_hidden = make_catalog_entity('catalog_model', 'hidden')
        hidden_entry = make_entry(e_hidden, ev_hidden, catalog_version=1, is_public=False)

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [entry.pk for entry in response.context['recent_catalog_models']]
        self.assertIn(pub_entry.pk, pks)
        self.assertIn(priv_entry.pk, pks)
        self.assertNotIn(hidden_entry.pk, pks)

    def test_context_has_stat_counts(self):
        e, ev = make_catalog_entity('catalog_model', 'm1')
        make_entry(e, ev, catalog_version=1, is_public=True)
        e2, ev2 = make_catalog_entity('catalog_dataset', 'd1')
        make_entry(e2, ev2, catalog_version=1, is_public=True)

        response = self.client.get(self.url)
        self.assertEqual(response.context['total_models'], 1)
        self.assertEqual(response.context['total_datasets'], 1)
        self.assertEqual(response.context['total_entries'], 2)

    def test_user_sees_entry_via_group_binding(self):
        e, ev = make_catalog_entity('catalog_model', 'group_model')
        entry = make_entry(e, ev, catalog_version=1, is_public=False)
        group = AccessGroup.objects.create(name='CatalogTeam')
        GroupMembership.objects.create(user=self.user, group=group, role=self.admin_role)
        ct = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=e.pk)

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [entry_.pk for entry_ in response.context['recent_catalog_models']]
        self.assertIn(entry.pk, pks)
```

- [ ] **Step 5: Run tests (expect failures — view not implemented yet)**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_view --settings pipes.settings.local
```

Expected: `test_page_loads_for_anonymous` and `test_page_loads_for_logged_in_user` pass (stub view returns 200); context tests fail with `KeyError` on `recent_catalog_models`.

- [ ] **Step 6: Commit**

```bash
git add pipes/catalog/models.py pipes/catalog/migrations/0002_catalogentry_is_public.py pipes/catalog/tests/__init__.py pipes/catalog/tests/test_catalog_view.py
git commit -m "feat: add is_public to CatalogEntry + scaffold catalog view tests"
```

---

### Task 2: Implement `CatalogView` with stats and RBAC

**Files:**
- Modify: `pipes/catalog/views/CatalogView.py`

**Interfaces:**
- Consumes: `CatalogEntry.is_public` (Task 1); `UserResourceBinding`, `GroupResourceBinding` from `pipes.access.models`; `ContentType` from `django.contrib.contenttypes.models`; `Entity` from `pipes.domain.models`
- Produces: context keys `recent_catalog_models`, `recent_catalog_datasets`, `total_models`, `total_datasets`, `total_entries` — each item in the lists is a `CatalogEntry` instance with `entry.entity_version.metadata` accessible

- [ ] **Step 1: Implement the view**

Replace the contents of `pipes/catalog/views/CatalogView.py`:

```python
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.views.generic import TemplateView

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.catalog.models import CatalogEntry
from pipes.domain.models import Entity


class CatalogView(TemplateView):
    template_name = "catalog.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user

        model_qs = self._visible_entries(user, 'catalog_model')
        dataset_qs = self._visible_entries(user, 'catalog_dataset')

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

    def _visible_entries(self, user, kind):
        public_q = Q(entity__kind=kind, is_public=True)

        if not user.is_authenticated:
            return CatalogEntry.objects.filter(public_q)

        if user.is_superuser:
            return CatalogEntry.objects.filter(entity__kind=kind)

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

- [ ] **Step 2: Run tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_view --settings pipes.settings.local
```

Expected: all 6 tests pass.

- [ ] **Step 3: Commit**

```bash
git add pipes/catalog/views/CatalogView.py
git commit -m "feat: implement CatalogView with public/RBAC visibility logic"
```

---

### Task 3: Create `catalog.css`

**Files:**
- Create: `pipes/catalog/static/css/catalog.css`

**Interfaces:**
- Produces: CSS classes `.catalog-hero`, `.catalog-hero .hero-content`, `.catalog-hero .hero-stats`, `.catalog-stat-card`, `.catalog-stat-icon`, `.catalog-entry-list`, `.catalog-entry-item` — used by Task 4 template

- [ ] **Step 1: Create the static directory and CSS file**

```bash
mkdir -p pipes/catalog/static/css
```

Create `pipes/catalog/static/css/catalog.css`:

```css
/* Catalog Hero */
.catalog-hero {
    background: linear-gradient(135deg, #f8f9fa 0%, #e9ecef 100%);
    border-radius: 12px;
    padding: 2.5rem 3rem;
    margin-bottom: 2.5rem;
    border: 1px solid #dee2e6;
    box-shadow: 0 2px 4px rgba(0, 0, 0, 0.05);
    display: flex;
    justify-content: space-between;
    align-items: center;
}

.catalog-hero .hero-title {
    font-size: 2.5rem;
    font-weight: 700;
    margin: 0 0 0.5rem 0;
    color: #212529;
}

.catalog-hero .hero-subtitle {
    font-size: 1.1rem;
    margin: 0;
    color: #6c757d;
}

.catalog-hero .hero-right {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 1rem;
}

.catalog-hero .hero-stats {
    display: flex;
    gap: 1.5rem;
}

/* Stat Cards */
.catalog-stat-card {
    background: white;
    border: 1px solid #dee2e6;
    border-radius: 12px;
    padding: 1.25rem 1.5rem;
    display: flex;
    align-items: center;
    gap: 1rem;
    min-width: 160px;
}

.catalog-stat-icon {
    width: 48px;
    height: 48px;
    border-radius: 10px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 1.5rem;
    color: white;
}

.catalog-stat-icon.bg-models {
    background: #0079C2;
}

.catalog-stat-icon.bg-datasets {
    background: #7DA544;
}

.catalog-stat-icon.bg-total {
    background: #FFC423;
    color: #212529;
}

.catalog-stat-value {
    font-size: 1.75rem;
    font-weight: 700;
    line-height: 1;
    margin-bottom: 0.25rem;
    color: #212529;
}

.catalog-stat-label {
    font-size: 0.875rem;
    color: #6c757d;
}

/* Section Title */
.catalog-section-title {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    font-size: 1.5rem;
    font-weight: 600;
    color: #212529;
    margin: 0 0 0.5rem 0;
}

.catalog-section-title i {
    font-size: 1.75rem;
    color: #0079C2;
}

/* Entry Lists */
.catalog-entry-list {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
}

.catalog-entry-item {
    display: flex;
    align-items: center;
    gap: 1rem;
    padding: 0.875rem 1rem;
    border-radius: 8px;
    background: #f9fafb;
    text-decoration: none;
    color: inherit;
}

.catalog-entry-item:hover {
    background: #e9ecef;
    color: inherit;
    text-decoration: none;
}

.catalog-entry-avatar {
    width: 40px;
    height: 40px;
    border-radius: 8px;
    display: flex;
    align-items: center;
    justify-content: center;
    color: white;
    font-size: 1.1rem;
    flex-shrink: 0;
}

.catalog-entry-avatar.avatar-model {
    background: #0079C2;
}

.catalog-entry-avatar.avatar-dataset {
    background: #7DA544;
}

.catalog-entry-name {
    font-weight: 600;
    color: #212529;
}

.catalog-entry-meta {
    font-size: 0.8125rem;
    color: #6c757d;
}

/* Public badge */
.catalog-public-badge {
    font-size: 0.7rem;
    padding: 0.15rem 0.45rem;
    border-radius: 4px;
    background: #d1e7dd;
    color: #0a3622;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
}

/* Responsive */
@media (max-width: 1024px) {
    .catalog-hero {
        flex-direction: column;
        align-items: flex-start;
        gap: 1.5rem;
    }

    .catalog-hero .hero-right {
        align-items: flex-start;
        width: 100%;
    }

    .catalog-hero .hero-stats {
        width: 100%;
        overflow-x: auto;
    }
}

@media (max-width: 768px) {
    .catalog-hero {
        padding: 1.5rem;
    }

    .catalog-hero .hero-title {
        font-size: 2rem;
    }

    .catalog-stat-card {
        min-width: 140px;
    }
}
```

- [ ] **Step 2: Collect static (verify Django can find it)**

```bash
docker compose exec app python manage.py collectstatic --noinput --settings pipes.settings.local 2>&1 | grep catalog
```

Expected: line mentioning `catalog.css` copied.

- [ ] **Step 3: Commit**

```bash
git add pipes/catalog/static/css/catalog.css
git commit -m "feat: add catalog.css with hero and entry list styles"
```

---

### Task 4: Implement `catalog.html` template

**Files:**
- Modify: `pipes/catalog/templates/catalog.html`

**Interfaces:**
- Consumes: context keys from Task 2 (`recent_catalog_models`, `recent_catalog_datasets`, `total_models`, `total_datasets`, `total_entries`); CSS classes from Task 3
- Each item in `recent_catalog_models` / `recent_catalog_datasets` is a `CatalogEntry` with:
  - `entry.entity_version.metadata` — dict; `metadata.name`, `metadata.get('type','')`, `metadata.get('version','')`, `metadata.get('data_format','')`
  - `entry.published_at` — datetime
  - `entry.is_public` — bool

- [ ] **Step 1: Write the template**

Replace `pipes/catalog/templates/catalog.html` with:

```django
{% extends "base.html" %}
{% load static %}

{% block title %}Catalog | PIPES{% endblock title %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/catalog.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item active" aria-current="page">
        <a href="{% url 'catalog' %}">Catalog</a>
      </li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "catalog-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
  <div class="container-fluid">

    {# Hero #}
    <div class="catalog-hero m-3">
      <div class="hero-content">
        <h1 class="hero-title">Catalog</h1>
        <p class="hero-subtitle">Published models and datasets</p>
      </div>
      <div class="hero-right">
        <div class="hero-stats">
          <div class="catalog-stat-card">
            <div class="catalog-stat-icon bg-models">
              <i class="fa-solid fa-cubes"></i>
            </div>
            <div>
              <div class="catalog-stat-value">{{ total_models }}</div>
              <div class="catalog-stat-label">Models</div>
            </div>
          </div>
          <div class="catalog-stat-card">
            <div class="catalog-stat-icon bg-datasets">
              <i class="fa-solid fa-database"></i>
            </div>
            <div>
              <div class="catalog-stat-value">{{ total_datasets }}</div>
              <div class="catalog-stat-label">Datasets</div>
            </div>
          </div>
          <div class="catalog-stat-card">
            <div class="catalog-stat-icon bg-total">
              <i class="fa-solid fa-layer-group"></i>
            </div>
            <div>
              <div class="catalog-stat-value">{{ total_entries }}</div>
              <div class="catalog-stat-label">Total Entries</div>
            </div>
          </div>
        </div>
      </div>
    </div>

    {# Recent entries #}
    <section class="my-4 m-3">
      <div class="mb-4">
        <h2 class="catalog-section-title">
          <i class="fa-solid fa-clock-rotate-left"></i>
          <span>Recently Published</span>
        </h2>
        <p class="text-muted">The latest catalog models and datasets published by your team.</p>
      </div>

      <div class="row g-4">

        {# Catalog Models panel #}
        <div class="col-lg-6">
          <div class="card h-100 shadow-sm border-0">
            <div class="card-header bg-white border-bottom border-2">
              <div class="d-flex justify-content-between align-items-center">
                <h3 class="h5 mb-0">
                  <i class="fa-solid fa-cubes text-primary"></i>
                  Recent Catalog Models
                </h3>
                <a href="#" class="btn btn-sm btn-outline-primary">
                  View all <i class="fa-solid fa-arrow-right"></i>
                </a>
              </div>
            </div>
            <div class="card-body">
              {% if recent_catalog_models %}
                <div class="catalog-entry-list">
                  {% for entry in recent_catalog_models %}
                    <div class="catalog-entry-item">
                      <div class="catalog-entry-avatar avatar-model">
                        <i class="fa-solid fa-cubes"></i>
                      </div>
                      <div class="flex-grow-1">
                        <div class="d-flex align-items-center gap-2">
                          <span class="catalog-entry-name">
                            {{ entry.entity_version.metadata.name }}
                          </span>
                          {% if entry.is_public %}
                            <span class="catalog-public-badge">Public</span>
                          {% endif %}
                        </div>
                        <div class="catalog-entry-meta d-flex gap-3 mt-1">
                          {% if entry.entity_version.metadata.type %}
                            <span>
                              <i class="fa-solid fa-tag"></i>
                              {{ entry.entity_version.metadata.type }}
                            </span>
                          {% endif %}
                          <span>
                            <i class="fa-regular fa-clock"></i>
                            {{ entry.published_at|timesince }} ago
                          </span>
                        </div>
                      </div>
                    </div>
                  {% endfor %}
                </div>
              {% else %}
                <div class="text-center py-5">
                  <i class="fa-solid fa-cubes text-muted" style="font-size:4rem;"></i>
                  <p class="fw-semibold mt-3 mb-1">No catalog models published yet</p>
                  <p class="text-muted mb-0">Publish a model to see it here</p>
                </div>
              {% endif %}
            </div>
          </div>
        </div>

        {# Catalog Datasets panel #}
        <div class="col-lg-6">
          <div class="card h-100 shadow-sm border-0">
            <div class="card-header bg-white border-bottom border-2">
              <div class="d-flex justify-content-between align-items-center">
                <h3 class="h5 mb-0">
                  <i class="fa-solid fa-database" style="color:#7DA544;"></i>
                  Recent Catalog Datasets
                </h3>
                <a href="#" class="btn btn-sm btn-outline-primary">
                  View all <i class="fa-solid fa-arrow-right"></i>
                </a>
              </div>
            </div>
            <div class="card-body">
              {% if recent_catalog_datasets %}
                <div class="catalog-entry-list">
                  {% for entry in recent_catalog_datasets %}
                    <div class="catalog-entry-item">
                      <div class="catalog-entry-avatar avatar-dataset">
                        <i class="fa-solid fa-database"></i>
                      </div>
                      <div class="flex-grow-1">
                        <div class="d-flex align-items-center gap-2">
                          <span class="catalog-entry-name">
                            {{ entry.entity_version.metadata.name }}
                          </span>
                          {% if entry.is_public %}
                            <span class="catalog-public-badge">Public</span>
                          {% endif %}
                        </div>
                        <div class="catalog-entry-meta d-flex gap-3 mt-1">
                          {% if entry.entity_version.metadata.version %}
                            <span>
                              <i class="fa-solid fa-code-branch"></i>
                              v{{ entry.entity_version.metadata.version }}
                            </span>
                          {% endif %}
                          {% if entry.entity_version.metadata.data_format %}
                            <span>
                              <i class="fa-solid fa-file"></i>
                              {{ entry.entity_version.metadata.data_format }}
                            </span>
                          {% endif %}
                          <span>
                            <i class="fa-regular fa-clock"></i>
                            {{ entry.published_at|timesince }} ago
                          </span>
                        </div>
                      </div>
                    </div>
                  {% endfor %}
                </div>
              {% else %}
                <div class="text-center py-5">
                  <i class="fa-solid fa-database text-muted" style="font-size:4rem;"></i>
                  <p class="fw-semibold mt-3 mb-1">No catalog datasets published yet</p>
                  <p class="text-muted mb-0">Publish a dataset to see it here</p>
                </div>
              {% endif %}
            </div>
          </div>
        </div>

      </div>
    </section>

    {% if messages %}
      <div class="m-3">
        {% for message in messages %}
          <div class="alert alert-{{ message.tags }} alert-dismissible fade show" role="alert">
            {{ message }}
            <button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="Close"></button>
          </div>
        {% endfor %}
      </div>
    {% endif %}

  </div>
{% endblock content %}
```

- [ ] **Step 2: Run all catalog tests**

```bash
docker compose exec app python manage.py test pipes.catalog.tests.test_catalog_view --settings pipes.settings.local
```

Expected: all 6 tests pass.

- [ ] **Step 3: Commit**

```bash
git add pipes/catalog/templates/catalog.html
git commit -m "feat: implement catalog landing page template"
```

---

## Self-Review

**Spec coverage check:**

| Spec requirement | Task |
|---|---|
| `is_public` on `CatalogEntry` | Task 1 |
| Migration | Task 1 |
| Public entries visible to anonymous | Task 2 (view) + Task 1 (tests) |
| Private entries visible via RBAC | Task 2 (view) + Task 1 (tests) |
| Hero stats: total_models, total_datasets, total_entries | Task 2 (view) + Task 4 (template) |
| Recent Catalog Models panel (5 entries) | Task 2 (view) + Task 4 (template) |
| Recent Catalog Datasets panel (5 entries) | Task 2 (view) + Task 4 (template) |
| Empty states | Task 4 (template) |
| `catalog.css` independent (no myproject.css import) | Task 3 |
| `.container-fluid` inside `.main-content` | Task 4 (template) |
| Left sidebar reused | Task 4 (template) |

All spec requirements are covered. No TBDs or placeholders present.
