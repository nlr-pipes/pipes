# Remove Project App — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move all UI functionality from `pipes.project` into `pipes.domain`, rewrite views/templates to operate on `Entity`+`EntityVersion`, add `ValidatorEntry` model with `entities` JSONField for generic sidebar nav, then delete the `project` app.

**Architecture:** Generic `pipes.domain` views filter `Entity` by `(family, kind)` from URL kwargs. A `ValidatorEntry` DB model (in `pipes.registry`) holds per-family `entities` JSON loaded from `registry.json` by `sync_validators`. The `project` app is deleted clean-slate — no data migration.

**Tech Stack:** Django 4+, PostgreSQL, Bootstrap 5, HTMX, Font Awesome

---

### Task 1: Add `is_active` + `is_public` to `Entity` and update admin

**Files:**
- Modify: `pipes/domain/models.py`
- Create: `pipes/domain/migrations/0007_entity_is_active_is_public.py`
- Modify: `pipes/domain/admin.py`

- [ ] **Step 1: Add fields to Entity model**

Open `pipes/domain/models.py`. After `name = models.CharField(...)` (line 8), add:

```python
is_active = models.BooleanField(verbose_name='Is Active', default=True)
is_public = models.BooleanField(verbose_name='Is Public', default=False)
```

- [ ] **Step 2: Generate and verify migration**

Run:
```bash
docker compose exec app python manage.py makemigrations domain --name entity_is_active_is_public --settings pipes.settings.local
```

Expected output: `Migrations for 'domain': pipes/domain/migrations/0007_entity_is_active_is_public.py`

Apply:
```bash
docker compose exec app python manage.py migrate domain --settings pipes.settings.local
```

- [ ] **Step 3: Update EntityAdmin**

In `pipes/domain/admin.py`, update `EntityAdmin`:

```python
@admin.register(Entity)
class EntityAdmin(admin.ModelAdmin):
    list_display = ['id', 'family', 'kind', 'name', 'is_active', 'is_public', 'created_at', 'created_by']
    list_filter = ['family', 'kind', 'is_active', 'is_public']
    search_fields = ['name', 'family', 'kind']
    readonly_fields = ['created_at', 'created_by']
```

- [ ] **Step 4: Run existing domain tests to verify no regression**

```bash
docker compose exec app python manage.py test pipes.domain --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/domain/models.py pipes/domain/migrations/0007_entity_is_active_is_public.py pipes/domain/admin.py
git commit -m "feat(domain): add is_active and is_public fields to Entity"
```

---

### Task 2: `ValidatorEntry` model + populate `registry.json` files

**Files:**
- Modify: `pipes/registry/models.py`
- Create: `pipes/registry/migrations/0001_initial.py`
- Modify: `pipes/registry/default/registry.json`
- Modify: `pipes/registry/ifact/registry.json`
- Create: `pipes/registry/management/__init__.py`
- Create: `pipes/registry/management/commands/__init__.py`
- Create: `pipes/registry/management/commands/sync_validators.py`
- Modify: `pipes/registry/admin.py`
- Modify: `pipes/registry/apps.py`
- Modify: `pipes/settings/base.py` — add `pipes.registry` to INSTALLED_APPS

**Note:** `pipes/registry/models.py` is currently empty (one blank line). `pipes/registry/admin.py` and `pipes/registry/apps.py` are also empty.

- [ ] **Step 1: Write failing test**

Create `pipes/registry/tests/__init__.py` (empty) and `pipes/registry/tests/test_sync_validators.py`:

```python
from django.test import TestCase
from pipes.registry.models import ValidatorEntry
from django.core.management import call_command


class SyncValidatorsTest(TestCase):

    def test_sync_creates_default_entry(self):
        call_command('sync_validators')
        entry = ValidatorEntry.objects.filter(family='default').first()
        self.assertIsNotNone(entry)
        self.assertEqual(entry.display_name, 'Default')
        self.assertTrue(entry.is_builtin)
        self.assertIsInstance(entry.entities, list)
        self.assertTrue(len(entry.entities) > 0)
        kinds = [e['kind'] for e in entry.entities]
        self.assertIn('project', kinds)

    def test_sync_creates_ifact_entry(self):
        call_command('sync_validators')
        entry = ValidatorEntry.objects.filter(family='ifact').first()
        self.assertIsNotNone(entry)
        self.assertFalse(entry.is_builtin)
        kinds = [e['kind'] for e in entry.entities]
        self.assertIn('usecase', kinds)

    def test_sync_is_idempotent(self):
        call_command('sync_validators')
        call_command('sync_validators')
        self.assertEqual(ValidatorEntry.objects.count(), 2)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.registry.tests.test_sync_validators --settings pipes.settings.local
```

Expected: FAIL — `ModuleNotFoundError` or similar (model doesn't exist yet).

- [ ] **Step 3: Register `pipes.registry` in INSTALLED_APPS**

In `pipes/settings/base.py`, add `"pipes.registry"` to the Custom apps section (before `"pipes.workspace"`):

```python
# Custom apps
"pipes.access",
"pipes.accounts",
"pipes.catalog",
"pipes.configs",
"pipes.diagrams",
"pipes.domain",
"pipes.docs",
"pipes.home",
"pipes.project",
"pipes.registry",
"pipes.workspace",
```

- [ ] **Step 4: Implement `ValidatorEntry` model**

Write `pipes/registry/models.py`:

```python
from django.db import models


class ValidatorEntry(models.Model):
    family = models.CharField(max_length=100, unique=True, verbose_name='Family')
    display_name = models.CharField(max_length=200, verbose_name='Display Name')
    python_path = models.CharField(max_length=500, verbose_name='Python Path')
    is_builtin = models.BooleanField(default=False, verbose_name='Is Built-in')
    version = models.CharField(max_length=50, blank=True, verbose_name='Version')
    entities = models.JSONField(default=list, blank=True, verbose_name='Entities')

    class Meta:
        verbose_name = 'Validator Entry'
        verbose_name_plural = 'Validator Entries'
        db_table = 'pipes_registry_validators'

    def __str__(self):
        return f"{self.family} ({self.display_name})"
```

- [ ] **Step 5: Generate migration**

```bash
docker compose exec app python manage.py makemigrations registry --name initial --settings pipes.settings.local
```

Expected: `Migrations for 'registry': pipes/registry/migrations/0001_initial.py`

Apply:
```bash
docker compose exec app python manage.py migrate registry --settings pipes.settings.local
```

- [ ] **Step 6: Add admin for ValidatorEntry**

Write `pipes/registry/admin.py`:

```python
from django.contrib import admin
from .models import ValidatorEntry


@admin.register(ValidatorEntry)
class ValidatorEntryAdmin(admin.ModelAdmin):
    list_display = ['family', 'display_name', 'is_builtin', 'version']
    list_filter = ['is_builtin']
```

- [ ] **Step 7: Write `registry.json` for `default` family**

Write `pipes/registry/default/registry.json`:

```json
{
  "family": "default",
  "display_name": "Default",
  "python_path": "pipes.registry.default.validators.DefaultValidator",
  "is_builtin": true,
  "version": "1.0.0",
  "entities": [
    {
      "kind": "project",
      "label": "Projects",
      "icon": "fa-diagram-project",
      "attrs": [
        {"attr": "milestones", "label": "Milestones", "icon": "fa-flag"}
      ]
    },
    {"kind": "phase",    "label": "Phases",     "icon": "fa-sitemap"},
    {"kind": "model",    "label": "Models",     "icon": "fa-gear"},
    {"kind": "modelrun", "label": "Model Runs", "icon": "fa-play"},
    {"kind": "dataset",  "label": "Datasets",   "icon": "fa-database"},
    {"kind": "task",     "label": "Tasks",      "icon": "fa-list-check"}
  ]
}
```

- [ ] **Step 8: Write `registry.json` for `ifact` family**

Write `pipes/registry/ifact/registry.json`:

```json
{
  "family": "ifact",
  "display_name": "IFACT",
  "python_path": "pipes.registry.ifact.validators.IfactValidator",
  "is_builtin": false,
  "version": "0.1.0",
  "entities": [
    {"kind": "usecase", "label": "Use Cases", "icon": "fa-list"},
    {"kind": "tool",    "label": "Tools",     "icon": "fa-wrench"},
    {"kind": "dataset", "label": "Datasets",  "icon": "fa-database"}
  ]
}
```

- [ ] **Step 9: Create `sync_validators` management command**

Create directories:
```bash
mkdir -p pipes/registry/management/commands
touch pipes/registry/management/__init__.py
touch pipes/registry/management/commands/__init__.py
```

Write `pipes/registry/management/commands/sync_validators.py`:

```python
import json
import os

from django.core.management.base import BaseCommand

from pipes.registry.models import ValidatorEntry


class Command(BaseCommand):
    help = 'Sync ValidatorEntry rows from registry.json files'

    def handle(self, *args, **options):
        registry_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        )
        for entry_name in os.listdir(registry_dir):
            entry_path = os.path.join(registry_dir, entry_name)
            json_path = os.path.join(entry_path, 'registry.json')
            if not os.path.isdir(entry_path) or not os.path.isfile(json_path):
                continue
            with open(json_path) as f:
                data = json.load(f)
            ValidatorEntry.objects.update_or_create(
                family=data['family'],
                defaults={
                    'display_name': data.get('display_name', data['family']),
                    'python_path': data.get('python_path', ''),
                    'is_builtin': data.get('is_builtin', False),
                    'version': data.get('version', ''),
                    'entities': data.get('entities', []),
                },
            )
            self.stdout.write(f"  synced: {data['family']}")
```

- [ ] **Step 10: Run the test**

```bash
docker compose exec app python manage.py test pipes.registry.tests.test_sync_validators --settings pipes.settings.local
```

Expected: all 3 tests pass.

- [ ] **Step 11: Commit**

```bash
git add pipes/registry/models.py pipes/registry/migrations/ pipes/registry/admin.py \
        pipes/registry/management/ pipes/registry/tests/ \
        pipes/registry/default/registry.json pipes/registry/ifact/registry.json \
        pipes/settings/base.py
git commit -m "feat(registry): add ValidatorEntry model, registry.json files, sync_validators command"
```

---

### Task 3: `EntityContextMixin`, `EntityPipelineView`, `EntityTimelineView`

**Files:**
- Create: `pipes/domain/views/EntityContextMixin.py`
- Create: `pipes/domain/views/EntityPipelineView.py`
- Create: `pipes/domain/views/EntityTimelineView.py`
- Modify: `pipes/domain/views/__init__.py` (create if absent)

These are the simplest views — good starting point for the domain view layer.

- [ ] **Step 1: Write failing tests**

Create `pipes/domain/tests/test_entity_pipeline_timeline_views.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.domain.models import Entity, EntityVersion


def make_entity(family='default', kind='project', name='Test'):
    return Entity.objects.create(family=family, kind=kind, name=name)


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class EntityContextMixinTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u1', password='pass')
        self.entity = make_entity()
        self.client.force_login(self.user)

    def test_pipeline_with_valid_k_sets_entity_in_context(self):
        url = reverse('entity_pipeline', kwargs={'pk': self.entity.pk})
        response = self.client.get(url + f'?k={self.entity.pk}')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['entity'].pk, self.entity.pk)

    def test_pipeline_without_k_entity_is_none(self):
        url = reverse('entity_pipeline', kwargs={'pk': self.entity.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context['entity'])

    def test_timeline_renders(self):
        url = reverse('entity_timeline', kwargs={'pk': self.entity.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
```

- [ ] **Step 2: Run test to verify failure**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_entity_pipeline_timeline_views --settings pipes.settings.local
```

Expected: FAIL — URL names not registered yet.

- [ ] **Step 3: Create `EntityContextMixin`**

Write `pipes/domain/views/EntityContextMixin.py`:

```python
from pipes.domain.models import Entity


class EntityContextMixin:
    def get_entity(self):
        entity_id = self.request.GET.get('k')
        if not entity_id:
            return None
        return Entity.objects.filter(pk=entity_id).first()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['entity'] = self.get_entity()
        return context
```

- [ ] **Step 4: Create `EntityPipelineView`**

Write `pipes/domain/views/EntityPipelineView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView

from .EntityContextMixin import EntityContextMixin


class EntityPipelineView(LoginRequiredMixin, EntityContextMixin, TemplateView):
    template_name = 'entity-pipeline.html'
```

- [ ] **Step 5: Create `EntityTimelineView`**

Write `pipes/domain/views/EntityTimelineView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView

from .EntityContextMixin import EntityContextMixin


class EntityTimelineView(LoginRequiredMixin, EntityContextMixin, TemplateView):
    template_name = 'entity-timeline.html'
```

- [ ] **Step 6: Create `pipes/domain/views/__init__.py`**

Write `pipes/domain/views/__init__.py`:

```python
from .EntityContextMixin import EntityContextMixin
from .EntityPipelineView import EntityPipelineView
from .EntityTimelineView import EntityTimelineView
```

- [ ] **Step 7: Add minimal URL wiring to `pipes/domain/urls.py` for pipeline/timeline**

Write `pipes/domain/urls.py` (partial — will be extended in Task 7):

```python
from django.urls import path

from pipes.domain.views import EntityPipelineView, EntityTimelineView

urlpatterns = [
    path("entity/<int:pk>/pipeline/",
         EntityPipelineView.as_view(), name="entity_pipeline"),
    path("entity/<int:pk>/timeline/",
         EntityTimelineView.as_view(), name="entity_timeline"),
]
```

- [ ] **Step 8: Register `pipes.domain.urls` in root `pipes/urls.py`**

In `pipes/urls.py`, add after the `pipes.configs.urls` line:

```python
path("", include("pipes.domain.urls")),
```

- [ ] **Step 9: Create stub templates**

Create `pipes/domain/templates/entity-pipeline.html`:

```html
{% extends "base.html" %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'workspace' %}">Workspace</a></li>
      {% if entity %}
      <li class="breadcrumb-item"><a href="{% url 'entity_overview' entity.pk %}">{{ entity.name }}</a></li>
      {% endif %}
      <li class="breadcrumb-item active">Pipeline</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "entity-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
  <div class="container my-5">
    <div class="row justify-content-center">
      <div class="col-lg-10">
        <h1 class="display-5 fw-bold text-primary">Pipeline Diagram</h1>
        <p class="lead text-muted">Project pipeline and workflow visualization will be displayed here.</p>
      </div>
    </div>
  </div>
{% endblock content %}
```

Create `pipes/domain/templates/entity-timeline.html`:

```html
{% extends "base.html" %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'workspace' %}">Workspace</a></li>
      {% if entity %}
      <li class="breadcrumb-item"><a href="{% url 'entity_overview' entity.pk %}">{{ entity.name }}</a></li>
      {% endif %}
      <li class="breadcrumb-item active">Timeline</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "entity-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
  <div class="container my-5">
    <div class="row justify-content-center">
      <div class="col-lg-10">
        <h1 class="display-5 fw-bold text-primary">Pipeline Timeline</h1>
        <p class="lead text-muted">Project Timeline and Milestones will be displayed here.</p>
      </div>
    </div>
  </div>
{% endblock content %}
```

Also create stub `pipes/domain/templates/entity-left-sidebar.html` (minimal, will be replaced in Task 6):

```html
{# Placeholder — replaced in Task 6 #}
```

- [ ] **Step 10: Run tests**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_entity_pipeline_timeline_views --settings pipes.settings.local
```

Expected: all 3 pass.

- [ ] **Step 11: Commit**

```bash
git add pipes/domain/views/EntityContextMixin.py pipes/domain/views/EntityPipelineView.py \
        pipes/domain/views/EntityTimelineView.py pipes/domain/views/__init__.py \
        pipes/domain/urls.py pipes/urls.py \
        pipes/domain/templates/entity-pipeline.html pipes/domain/templates/entity-timeline.html \
        pipes/domain/templates/entity-left-sidebar.html
git commit -m "feat(domain): add EntityContextMixin, EntityPipelineView, EntityTimelineView"
```

---

### Task 4: `EntityListView`

**Files:**
- Create: `pipes/domain/views/EntityListView.py`
- Modify: `pipes/domain/views/__init__.py`
- Modify: `pipes/domain/urls.py`
- Create: `pipes/domain/tests/test_entity_list_view.py`
- Create: `pipes/domain/templates/entity-list.html`

- [ ] **Step 1: Write failing tests**

Create `pipes/domain/tests/test_entity_list_view.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.domain.models import Entity, EntityVersion


def make_entity(family, kind, name, user=None):
    e = Entity.objects.create(family=family, kind=kind, name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name, 'title': name + ' title',
            'owner': {'first_name': 'Alice', 'last_name': 'Smith', 'email': 'a@b.com'},
            'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
        },
    )
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class EntityListRBACTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.other = User.objects.create_user(username='u2', password='pass')
        self.url = reverse('entity_list', kwargs={'family': 'default', 'kind': 'project'})

    def test_unauthenticated_redirects(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])

    def test_user_sees_only_entities_with_direct_binding(self):
        e_mine = make_entity('default', 'project', 'mine', self.user)
        e_other = make_entity('default', 'project', 'other', self.other)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e_mine.pk, role=self.admin_role
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        pks = [e.pk for e in response.context['entities']]
        self.assertIn(e_mine.pk, pks)
        self.assertNotIn(e_other.pk, pks)

    def test_user_sees_entity_via_group_binding(self):
        entity = make_entity('default', 'project', 'shared', self.other)
        group = AccessGroup.objects.create(name='Team')
        GroupMembership.objects.create(user=self.user, group=group, role=self.viewer_role)
        ct = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=entity.pk)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [e.pk for e in response.context['entities']]
        self.assertIn(entity.pk, pks)

    def test_superuser_sees_all(self):
        make_entity('default', 'project', 'p1', self.user)
        make_entity('default', 'project', 'p2', self.other)
        su = User.objects.create_superuser(username='admin', password='pass', email='a@a.com')
        self.client.force_login(su)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(list(response.context['entities'])), 2)

    def test_filters_by_family_and_kind(self):
        e_proj = make_entity('default', 'project', 'proj', self.user)
        e_phase = make_entity('default', 'phase', 'phase', self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e_proj.pk, role=self.admin_role
        )
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e_phase.pk, role=self.admin_role
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [e.pk for e in response.context['entities']]
        self.assertIn(e_proj.pk, pks)
        self.assertNotIn(e_phase.pk, pks)
```

- [ ] **Step 2: Run test to verify failure**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_entity_list_view --settings pipes.settings.local
```

Expected: FAIL — URL not registered.

- [ ] **Step 3: Implement `EntityListView`**

Write `pipes/domain/views/EntityListView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.views.generic import ListView

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.domain.models import Entity


class EntityListView(LoginRequiredMixin, ListView):
    model = Entity
    template_name = 'entity-list.html'
    context_object_name = 'entities'
    paginate_by = 50

    def get_queryset(self):
        family = self.kwargs['family']
        kind = self.kwargs['kind']
        qs = self._accessible_entities(self.request.user, family, kind)
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(versions__metadata__name__icontains=q)
                | Q(versions__metadata__title__icontains=q)
                | Q(versions__metadata__owner__first_name__icontains=q)
                | Q(versions__metadata__owner__last_name__icontains=q)
            ).distinct()
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['family'] = self.kwargs['family']
        ctx['kind'] = self.kwargs['kind']
        ctx['q'] = self.request.GET.get('q', '')

        entities = ctx['entities']
        ct = ContentType.objects.get_for_model(Entity)
        entity_pks = [e.pk for e in entities]

        bindings = GroupResourceBinding.objects.filter(
            content_type=ct,
            object_id__in=entity_pks,
        ).select_related('group')

        groups_by_entity = {}
        for b in bindings:
            groups_by_entity.setdefault(b.object_id, []).append(b.group)

        for entity in entities:
            entity.access_groups = groups_by_entity.get(entity.pk, [])
            groups = groups_by_entity.get(entity.pk, [])
            if groups:
                group_pks = [g.pk for g in groups]
                entity.collaborator_count = (
                    GroupMembership.objects
                    .filter(group__pk__in=group_pks)
                    .values('user')
                    .distinct()
                    .count()
                )
            else:
                entity.collaborator_count = 0

        return ctx

    def _accessible_entities(self, user, family, kind):
        if user.is_superuser:
            return Entity.objects.filter(family=family, kind=kind)

        ct = ContentType.objects.get_for_model(Entity)
        direct_ids = UserResourceBinding.objects.filter(
            user=user, content_type=ct,
        ).values_list('object_id', flat=True)

        group_ids = GroupResourceBinding.objects.filter(
            content_type=ct,
            group__memberships__user=user,
        ).values_list('object_id', flat=True)

        return Entity.objects.filter(
            family=family, kind=kind,
        ).filter(
            Q(pk__in=direct_ids) | Q(pk__in=group_ids)
        ).distinct()
```

- [ ] **Step 4: Create `entity-list.html` template**

Create `pipes/domain/templates/entity-list.html`:

```html
{% extends "base.html" %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'workspace' %}">Workspace</a></li>
      <li class="breadcrumb-item active" aria-current="page">{{ kind|capfirst }}s</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "workspace-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  <div class="d-flex justify-content-between align-items-center mb-4">
    <div>
      <h4 class="mb-1 fw-semibold">My {{ kind|capfirst }}s</h4>
      <p class="text-muted small mb-0">{{ kind|capfirst }}s you created or have access to through your groups.</p>
    </div>
    <div class="d-flex gap-2">
      <a href="{% url 'config_record_create' %}" class="btn" style="background-color:#0079C2;color:#fff;">
        <i class="fa-solid fa-file-code me-1"></i>Create via Config
      </a>
      <a href="{% url 'diagram_record_create' %}" class="btn btn-outline-secondary">
        <i class="fa-solid fa-diagram-project me-1"></i>Create via Diagram
      </a>
    </div>
  </div>

  {% if entities or q %}
  <form method="get" class="mb-3">
    <div class="input-group" style="max-width:400px;">
      <input type="text" name="q" class="form-control" placeholder="Search…" value="{{ q }}">
      <button class="btn" style="border-color:#ced4da;background-color:#fff;" type="submit">
        <i class="fa-solid fa-magnifying-glass text-muted"></i>
      </button>
      {% if q %}
        <a href="{% url 'entity_list' family kind %}" class="btn" style="border-color:#ced4da;background-color:#fff;">Clear</a>
      {% endif %}
    </div>
  </form>
  {% endif %}

  <div class="card border-0">
    {% if entities %}
    <div class="table-responsive">
      <table class="table table-hover mb-0">
        <thead class="table-light">
          <tr>
            <th scope="col" class="ps-4">Name</th>
            <th scope="col">Title</th>
            <th scope="col">Owner</th>
            <th scope="col">Created</th>
            <th scope="col">Access Groups</th>
          </tr>
        </thead>
        <tbody>
          {% for entity in entities %}
          <tr>
            <td class="ps-4 fw-medium">
              <a href="{% url 'entity_overview' entity.pk %}">{{ entity.current_version.metadata.name|default:entity.name }}</a>
            </td>
            <td class="text-muted small">{{ entity.current_version.metadata.title|default:"—" }}</td>
            <td class="text-muted small">
              {{ entity.current_version.metadata.owner.first_name }} {{ entity.current_version.metadata.owner.last_name }}
            </td>
            <td class="text-muted small">{{ entity.created_at|date:"Y-m-d" }}</td>
            <td class="small">
              {% if entity.access_groups %}
                {% for group in entity.access_groups %}
                  <a href="{% url 'access_group_detail' group.pk %}" class="me-2">{{ group.name }}</a>
                {% endfor %}
              {% else %}
                <span class="text-muted">—</span>
              {% endif %}
            </td>
          </tr>
          {% endfor %}
        </tbody>
      </table>
    </div>

    {% if is_paginated %}
    <div class="d-flex justify-content-center mt-3 pb-3">
      <nav aria-label="Entity list pagination">
        <ul class="pagination pagination-sm mb-0">
          {% if page_obj.has_previous %}
            <li class="page-item">
              <a class="page-link" href="?{% if q %}q={{ q }}&{% endif %}page={{ page_obj.previous_page_number }}">
                <i class="fa-solid fa-chevron-left"></i>
              </a>
            </li>
          {% endif %}
          {% for num in page_obj.paginator.page_range %}
            {% if page_obj.number == num %}
              <li class="page-item active"><span class="page-link">{{ num }}</span></li>
            {% elif num > page_obj.number|add:"-3" and num < page_obj.number|add:"3" %}
              <li class="page-item">
                <a class="page-link" href="?{% if q %}q={{ q }}&{% endif %}page={{ num }}">{{ num }}</a>
              </li>
            {% endif %}
          {% endfor %}
          {% if page_obj.has_next %}
            <li class="page-item">
              <a class="page-link" href="?{% if q %}q={{ q }}&{% endif %}page={{ page_obj.next_page_number }}">
                <i class="fa-solid fa-chevron-right"></i>
              </a>
            </li>
          {% endif %}
        </ul>
      </nav>
    </div>
    {% endif %}

    {% else %}
    <div class="card-body text-center py-5">
      <i class="fa-regular fa-folder-open fa-2x text-muted mb-3"></i>
      {% if q %}
        <p class="text-muted mb-3">No {{ kind }}s match "<strong>{{ q }}</strong>".</p>
        <a href="{% url 'entity_list' family kind %}" class="btn btn-outline-secondary">Clear search</a>
      {% else %}
        <p class="text-muted mb-3">No {{ kind }}s found.</p>
      {% endif %}
    </div>
    {% endif %}
  </div>

</div>
{% endblock content %}
```

- [ ] **Step 5: Add URL pattern and update `__init__.py`**

Update `pipes/domain/views/__init__.py`:

```python
from .EntityContextMixin import EntityContextMixin
from .EntityListView import EntityListView
from .EntityPipelineView import EntityPipelineView
from .EntityTimelineView import EntityTimelineView
```

Add to `pipes/domain/urls.py`:

```python
from django.urls import path
from pipes.domain.views import EntityListView, EntityPipelineView, EntityTimelineView

urlpatterns = [
    path("workspace/entities/<str:family>/<str:kind>/",
         EntityListView.as_view(), name="entity_list"),
    path("entity/<int:pk>/pipeline/",
         EntityPipelineView.as_view(), name="entity_pipeline"),
    path("entity/<int:pk>/timeline/",
         EntityTimelineView.as_view(), name="entity_timeline"),
]
```

- [ ] **Step 6: Run tests**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_entity_list_view --settings pipes.settings.local
```

Expected: all 5 tests pass.

- [ ] **Step 7: Commit**

```bash
git add pipes/domain/views/EntityListView.py pipes/domain/views/__init__.py \
        pipes/domain/urls.py pipes/domain/templates/entity-list.html \
        pipes/domain/tests/test_entity_list_view.py
git commit -m "feat(domain): add EntityListView with RBAC filtering"
```

---

### Task 5: `EntityOverviewView` + `EntityAccessGroupAddView` + `EntityAccessGroupRevokeView`

**Files:**
- Create: `pipes/domain/views/EntityOverviewView.py`
- Create: `pipes/domain/views/EntityAccessGroupAddView.py`
- Create: `pipes/domain/views/EntityAccessGroupRevokeView.py`
- Modify: `pipes/domain/views/__init__.py`
- Create: `pipes/domain/tests/test_entity_overview_view.py`
- Create: `pipes/domain/tests/test_entity_access_group_views.py`
- Create: `pipes/domain/templates/entity-overview.html`
- Create: `pipes/domain/templates/partials/entity-collaborators.html`
- Modify: `pipes/domain/static/css/domain.css`

- [ ] **Step 1: Write failing tests for overview**

Create `pipes/domain/tests/test_entity_overview_view.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.domain.models import Entity, EntityVersion


def make_entity(user=None):
    e = Entity.objects.create(family='default', kind='project', name='Test', created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': 'Test', 'title': 'Test Title',
            'owner': {'first_name': 'Alice', 'last_name': 'Smith', 'email': 'a@b.com'},
            'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
        },
    )
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class EntityOverviewViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.entity = make_entity(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.entity.pk, role=self.admin_role
        )
        self.url = reverse('entity_overview', kwargs={'pk': self.entity.pk})
        self.client.force_login(self.user)

    def test_returns_200(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_is_admin_true_for_admin_user(self):
        response = self.client.get(self.url)
        self.assertTrue(response.context['is_admin'])

    def test_is_admin_false_for_viewer(self):
        viewer = User.objects.create_user(username='viewer', password='pass')
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.entity.pk, role=self.viewer_role
        )
        self.client.force_login(viewer)
        response = self.client.get(self.url)
        self.assertFalse(response.context['is_admin'])

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_unauthorized_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.force_login(other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_collaborator_rows_include_group_members(self):
        group = AccessGroup.objects.create(name='Beta')
        member = User.objects.create_user(username='member', password='pass')
        GroupMembership.objects.create(user=member, group=group, role=self.viewer_role)
        ct = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=self.entity.pk)
        response = self.client.get(self.url)
        emails = [row['user'].email for row in response.context['collaborator_rows']]
        self.assertIn(member.email, emails)
```

- [ ] **Step 2: Write failing tests for access group views**

Create `pipes/domain/tests/test_entity_access_group_views.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.domain.models import Entity, EntityVersion


def make_entity(user=None):
    e = Entity.objects.create(family='default', kind='project', name='Test', created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': 'Test', 'title': '',
            'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'},
            'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
        },
    )
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class EntityAccessGroupAddViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.entity = make_entity(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.entity.pk, role=self.admin_role
        )
        self.group = AccessGroup.objects.create(name='Team A')
        GroupMembership.objects.create(user=self.user, group=self.group, role=self.admin_role)
        self.url = reverse('entity_access_group_add', kwargs={'pk': self.entity.pk})
        self.client.force_login(self.user)

    def test_add_group_creates_binding(self):
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 200)
        ct = ContentType.objects.get_for_model(Entity)
        self.assertTrue(
            GroupResourceBinding.objects.filter(
                group=self.group, content_type=ct, object_id=self.entity.pk
            ).exists()
        )

    def test_add_duplicate_returns_error(self):
        ct = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.entity.pk
        )
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertContains(response, 'already has access')

    def test_non_admin_forbidden(self):
        viewer = User.objects.create_user(username='viewer', password='pass')
        viewer_role = make_role('Viewer', 1)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.entity.pk, role=viewer_role
        )
        self.client.force_login(viewer)
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 403)


class EntityAccessGroupRevokeViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.entity = make_entity(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.entity.pk, role=self.admin_role
        )
        self.group = AccessGroup.objects.create(name='Team A')
        GroupMembership.objects.create(user=self.user, group=self.group, role=self.admin_role)
        self.binding = GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.entity.pk
        )
        self.url = reverse('entity_access_group_revoke', kwargs={'pk': self.entity.pk, 'gid': self.group.pk})
        self.client.force_login(self.user)

    def test_revoke_deletes_binding(self):
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(GroupResourceBinding.objects.filter(pk=self.binding.pk).exists())

    def test_non_admin_forbidden(self):
        viewer = User.objects.create_user(username='viewer', password='pass')
        viewer_role = make_role('Viewer', 1)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.entity.pk, role=viewer_role
        )
        self.client.force_login(viewer)
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 403)

    def test_revoke_blocked_when_last_admin(self):
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.filter(content_type=ct, object_id=self.entity.pk).delete()
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Cannot revoke')
        self.assertTrue(GroupResourceBinding.objects.filter(pk=self.binding.pk).exists())
```

- [ ] **Step 3: Run tests to verify failure**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_entity_overview_view pipes.domain.tests.test_entity_access_group_views --settings pipes.settings.local
```

Expected: FAIL — URL names not registered.

- [ ] **Step 4: Implement `EntityOverviewView`**

Write `pipes/domain/views/EntityOverviewView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity


def _collaborators_context(request, entity):
    ct = ContentType.objects.get_for_model(Entity)

    group_bindings = list(GroupResourceBinding.objects.filter(
        content_type=ct, object_id=entity.pk
    ).select_related('group'))

    collaborator_rows = []
    seen = set()

    for ub in UserResourceBinding.objects.filter(
        content_type=ct, object_id=entity.pk
    ).select_related('user', 'role'):
        key = (ub.user_id, None)
        if key not in seen:
            seen.add(key)
            collaborator_rows.append({'user': ub.user, 'role': ub.role, 'group': None})

    bound_group_ids = [gb.group_id for gb in group_bindings]
    memberships_by_group = {}
    for m in GroupMembership.objects.filter(
        group_id__in=bound_group_ids
    ).select_related('user', 'role', 'group'):
        memberships_by_group.setdefault(m.group_id, []).append(m)

    for gb in group_bindings:
        for m in memberships_by_group.get(gb.group_id, []):
            key = (m.user_id, gb.group_id)
            if key not in seen:
                seen.add(key)
                collaborator_rows.append({'user': m.user, 'role': m.role, 'group': gb.group})

    collaborator_rows.sort(key=lambda r: (r['user'].email, r['group'].name if r['group'] else ''))

    return {
        'group_bindings': group_bindings,
        'collaborator_rows': collaborator_rows,
        'user_groups': AccessGroup.objects.filter(memberships__user=request.user).distinct(),
        'is_admin': user_has_role_on_object(request.user, entity, min_level=4),
        'creator': entity.created_by,
    }


class EntityOverviewView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=1):
            raise PermissionDenied
        ctx = {'entity': entity}
        ctx.update(_collaborators_context(request, entity))
        return render(request, 'entity-overview.html', ctx)
```

- [ ] **Step 5: Implement `EntityAccessGroupAddView`**

Write `pipes/domain/views/EntityAccessGroupAddView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, GroupResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity


def _render_collaborators_partial(request, entity, error=None):
    from pipes.domain.views.EntityOverviewView import _collaborators_context
    ctx = _collaborators_context(request, entity)
    ctx['entity'] = entity
    ctx['error'] = error
    return render(request, 'partials/entity-collaborators.html', ctx)


class EntityAccessGroupAddView(LoginRequiredMixin, View):

    def post(self, request, pk):
        entity = get_object_or_404(Entity, pk=pk)
        if not user_has_role_on_object(request.user, entity, min_level=4):
            return HttpResponseForbidden()

        group_id = request.POST.get('group_id')
        if not group_id:
            return _render_collaborators_partial(request, entity, error='Please select a group.')
        group = get_object_or_404(AccessGroup, pk=group_id)

        ct = ContentType.objects.get_for_model(Entity)
        _, created = GroupResourceBinding.objects.get_or_create(
            group=group, content_type=ct, object_id=entity.pk,
        )
        if not created:
            error = f'"{group.name}" already has access to this entity.'
            return _render_collaborators_partial(request, entity, error=error)

        return _render_collaborators_partial(request, entity)
```

- [ ] **Step 6: Implement `EntityAccessGroupRevokeView`**

Write `pipes/domain/views/EntityAccessGroupRevokeView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity
from pipes.domain.views.EntityAccessGroupAddView import _render_collaborators_partial


def _last_admin_check(entity, exclude_grb_pk=None):
    ct = ContentType.objects.get_for_model(Entity)

    if UserResourceBinding.objects.filter(
        content_type=ct, object_id=entity.pk, role__level__gte=4
    ).exists():
        return True

    grb_qs = GroupResourceBinding.objects.filter(content_type=ct, object_id=entity.pk)
    if exclude_grb_pk:
        grb_qs = grb_qs.exclude(pk=exclude_grb_pk)

    return GroupMembership.objects.filter(
        role__level__gte=4,
        group__resource_bindings__in=grb_qs,
    ).exists()


class EntityAccessGroupRevokeView(LoginRequiredMixin, View):

    def post(self, request, pk, gid):
        entity = get_object_or_404(Entity, pk=pk)
        if not user_has_role_on_object(request.user, entity, min_level=4):
            return HttpResponseForbidden()

        ct = ContentType.objects.get_for_model(Entity)
        binding = GroupResourceBinding.objects.filter(
            group_id=gid, content_type=ct, object_id=entity.pk
        ).first()

        if binding is None:
            return _render_collaborators_partial(request, entity)

        if not _last_admin_check(entity, exclude_grb_pk=binding.pk):
            error = 'Cannot revoke: at least one Admin must remain on this entity.'
            return _render_collaborators_partial(request, entity, error=error)

        binding.delete()
        return _render_collaborators_partial(request, entity)
```

- [ ] **Step 7: Create `entity-overview.html` template**

Create `pipes/domain/templates/entity-overview.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/domain.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'workspace' %}">Workspace</a></li>
      <li class="breadcrumb-item"><a href="{% url 'entity_list' entity.family entity.kind %}">{{ entity.kind|capfirst }}s</a></li>
      <li class="breadcrumb-item active"><a href="{% url 'entity_overview' entity.pk %}">{{ entity.current_version.metadata.name|default:entity.name }}</a></li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "entity-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  <div class="mb-4">
    <h4 class="mb-1 fw-semibold">
      {{ entity.current_version.metadata.name|default:entity.name }}
      <span class="badge ms-2" style="{% if entity.is_active %}background-color:#7DA544;{% else %}background-color:#626D72;{% endif %} font-size:0.65rem; vertical-align:middle;">
        {% if entity.is_active %}Active{% else %}Inactive{% endif %}
      </span>
      {% if entity.is_public %}
        <span class="badge ms-1" style="background-color:#0079C2; font-size:0.65rem; vertical-align:middle;">Public</span>
      {% else %}
        <span class="badge ms-1" style="background-color:#626D72; font-size:0.65rem; vertical-align:middle;">Private</span>
      {% endif %}
    </h4>
    {% if entity.current_version.metadata.title %}
      <p class="text-muted small mb-0">{{ entity.current_version.metadata.title }}</p>
    {% endif %}
  </div>

  <div class="row g-4">
    <div class="col-lg-8">
      <div class="card border-0 shadow-sm mb-4">
        <div class="card-body p-0">
          <table class="table table-bordered mb-0 proj-info-table">
            <colgroup>
              <col style="width:220px">
              <col>
            </colgroup>

            {% with meta=entity.current_version.metadata %}

            {% if meta.description %}
            <tr>
              <td colspan="2" class="table-light fw-semibold section-header">
                <i class="fa-solid fa-align-left me-2" style="color:#0079C2;"></i>Description
              </td>
            </tr>
            <tr>
              <td colspan="2" class="py-3">{{ meta.description }}</td>
            </tr>
            {% endif %}

            <tr>
              <td colspan="2" class="table-light fw-semibold section-header">
                <i class="fa-solid fa-user me-2" style="color:#0079C2;"></i>Owner
              </td>
            </tr>
            <tr>
              <td class="text-muted py-3">Name</td>
              <td class="py-3">{{ meta.owner.first_name }} {{ meta.owner.last_name }}</td>
            </tr>
            <tr>
              <td class="text-muted py-3">Email</td>
              <td class="py-3">{{ meta.owner.email|default:"—" }}</td>
            </tr>

            <tr>
              <td colspan="2" class="table-light fw-semibold section-header">
                <i class="fa-regular fa-calendar-days me-2" style="color:#0079C2;"></i>Schedule
              </td>
            </tr>
            <tr>
              <td class="text-muted py-3">Start Date</td>
              <td class="py-3">{{ meta.scheduled_start|slice:":10" }}</td>
            </tr>
            <tr>
              <td class="text-muted py-3">End Date</td>
              <td class="py-3">{{ meta.scheduled_end|slice:":10" }}</td>
            </tr>

            {% if meta.milestones %}
            <tr>
              <td colspan="2" class="table-light fw-semibold section-header">
                <i class="fa-solid fa-flag me-2" style="color:#0079C2;"></i>Milestones
              </td>
            </tr>
            {% for m in meta.milestones %}
            <tr>
              <td class="py-3">{{ m.name }}</td>
              <td class="py-3">
                <div class="text-muted">Due Date: {{ m.date|slice:":10" }}</div>
                <div>{{ m.description|default:"—" }}</div>
              </td>
            </tr>
            {% endfor %}
            {% endif %}

            {% if meta.assumptions %}
            <tr>
              <td colspan="2" class="table-light fw-semibold section-header">
                <i class="fa-solid fa-lightbulb me-2" style="color:#0079C2;"></i>Assumptions
              </td>
            </tr>
            {% for a in meta.assumptions %}
            <tr>
              <td class="py-3">{{ a.name }}</td>
              <td class="text-muted py-3">{{ a.description|default:"—" }}</td>
            </tr>
            {% endfor %}
            {% endif %}

            {% if meta.requirements %}
            <tr>
              <td colspan="2" class="table-light fw-semibold section-header">
                <i class="fa-solid fa-list-check me-2" style="color:#0079C2;"></i>Requirements
              </td>
            </tr>
            {% for r in meta.requirements %}
            <tr>
              <td class="py-3">{{ r.name }}</td>
              <td class="text-muted py-3">{{ r.value }}</td>
            </tr>
            {% endfor %}
            {% endif %}

            {% if meta.scenarios %}
            <tr>
              <td colspan="2" class="table-light fw-semibold section-header">
                <i class="fa-solid fa-code-branch me-2" style="color:#0079C2;"></i>Scenarios
              </td>
            </tr>
            {% for s in meta.scenarios %}
            <tr>
              <td class="fw-medium py-3">{{ s.name }}</td>
              <td class="text-muted py-3">{{ s.description|default:"—" }}</td>
            </tr>
            {% endfor %}
            {% endif %}

            {% if meta.sensitivities %}
            <tr>
              <td colspan="2" class="table-light fw-semibold section-header">
                <i class="fa-solid fa-sliders me-2" style="color:#0079C2;"></i>Sensitivities
              </td>
            </tr>
            {% for s in meta.sensitivities %}
            <tr>
              <td class="fw-medium py-3">{{ s.name }}</td>
              <td class="text-muted py-3">{{ s.description|default:"—" }}</td>
            </tr>
            {% endfor %}
            {% endif %}

            {% endwith %}
          </table>
        </div>
      </div>
    </div>

    <div class="col-lg-4">
      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header bg-transparent border-bottom d-flex justify-content-between align-items-start">
          <div>
            <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-users me-2" style="color:#0079C2;"></i>Collaborators</h6>
            <p class="text-muted mb-0 mt-1" style="font-size:0.75rem;">Users with access to this entity.</p>
          </div>
          {% if is_admin %}
          <button type="button" class="btn btn-sm flex-shrink-0 ms-2" style="background-color:#0079C2;color:#fff;"
                  data-bs-toggle="modal" data-bs-target="#accessGroupsModal">
            <i class="fa-solid fa-pen-to-square me-1"></i>Manage
          </button>
          {% endif %}
        </div>
        {% if collaborator_rows %}
        <div class="table-responsive ps-3">
          <table class="table table-sm k-table mb-0" style="font-size:0.8rem;">
            <thead>
              <tr>
                <th>Email</th><th>Full Name</th><th>Group</th><th>Role</th>
              </tr>
            </thead>
            <tbody>
              {% for row in collaborator_rows %}
              <tr>
                <td>{{ row.user.email }}</td>
                <td>{{ row.user.get_full_name|default:"—" }}</td>
                <td>{{ row.group.name|default:"—" }}</td>
                <td>
                  {% with rn=row.role.name %}
                  <span class="badge rounded-pill" style="font-size:0.65rem;background-color:{% if rn == 'Admin' %}#0079C2{% elif rn == 'Editor' %}#7DA544{% elif rn == 'Contributor' %}#00A3E4{% else %}#626D72{% endif %};">
                    {{ rn }}
                  </span>
                  {% endwith %}
                </td>
              </tr>
              {% endfor %}
            </tbody>
          </table>
        </div>
        {% else %}
        <div class="card-body small"><p class="text-muted mb-0">No collaborators yet.</p></div>
        {% endif %}
      </div>

      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header bg-transparent border-bottom">
          <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-circle-info me-2" style="color:#0079C2;"></i>Creator</h6>
        </div>
        <div class="card-body small">
          <p class="text-muted mb-1">Created by</p>
          <p class="mb-2">{{ entity.created_by.get_full_name|default:entity.created_by.email|default:"—" }}</p>
          <p class="text-muted mb-1">Created</p>
          <p class="mb-0">{{ entity.created_at|date:"Y-m-d" }}</p>
        </div>
      </div>
    </div>
  </div>

  {% if is_admin %}
  <div class="modal fade" id="accessGroupsModal" tabindex="-1" aria-labelledby="accessGroupsModalLabel" aria-hidden="true">
    <div class="modal-dialog modal-dialog-scrollable" style="max-width:520px;">
      <div class="modal-content">
        <div class="modal-header">
          <h6 class="modal-title fw-semibold" id="accessGroupsModalLabel">
            <i class="fa-solid fa-users me-2"></i>Manage Access
          </h6>
          <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
        </div>
        <div class="modal-body">
          {% include "partials/entity-collaborators.html" %}
        </div>
      </div>
    </div>
  </div>
  <script>
    document.getElementById('accessGroupsModal').addEventListener('hidden.bs.modal', function () {
      if (this.dataset.changed === 'true') { window.location.reload(); }
    });
    document.getElementById('accessGroupsModal').addEventListener('htmx:afterRequest', function () {
      this.dataset.changed = 'true';
    });
  </script>
  {% endif %}

</div>
{% endblock content %}
```

- [ ] **Step 8: Create `partials/entity-collaborators.html` template**

Create `pipes/domain/templates/partials/entity-collaborators.html`:

```html
<div id="entity-collaborators-panel-body">

  {% if error %}
  <div class="alert alert-danger py-2 px-3 small mb-3">{{ error }}</div>
  {% endif %}

  <h6 class="small fw-semibold text-uppercase text-muted mb-2">Collaborators</h6>
  {% if collaborator_rows %}
  <div class="table-responsive mb-3">
    <table class="table table-sm k-table mb-0" style="font-size:0.8rem;">
      <thead>
        <tr>
          <th>Email</th><th>Full Name</th><th>Group</th><th>Role</th>
        </tr>
      </thead>
      <tbody>
        {% for row in collaborator_rows %}
        <tr>
          <td>{{ row.user.email }}</td>
          <td>{{ row.user.get_full_name|default:"—" }}</td>
          <td>{{ row.group.name|default:"—" }}</td>
          <td>
            {% with rn=row.role.name %}
            <span class="badge rounded-pill" style="font-size:0.65rem;background-color:{% if rn == 'Owner' or rn == 'Admin' %}#0079C2{% elif rn == 'Editor' %}#7DA544{% elif rn == 'Contributor' %}#00A3E4{% else %}#626D72{% endif %};">
              {{ rn }}
            </span>
            {% endwith %}
          </td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
  {% else %}
  <p class="text-muted small mb-3">No collaborators yet.</p>
  {% endif %}

  {% if is_admin %}
  <hr class="my-5">
  <h6 class="small fw-semibold text-uppercase text-muted mb-2">Add a Group</h6>
  <form hx-post="{% url 'entity_access_group_add' entity.pk %}"
        hx-target="#entity-collaborators-panel-body"
        hx-swap="outerHTML"
        class="mb-3">
    {% csrf_token %}
    <select name="group_id" class="form-select form-select-sm mb-2">
      <option value="">— Select group —</option>
      {% for group in user_groups %}
      <option value="{{ group.pk }}">{{ group.name }}</option>
      {% endfor %}
    </select>
    <button type="submit" class="btn w-100" style="background-color:#0079C2;color:#fff;">
      Grant Group Access
    </button>
  </form>

  <h6 class="small fw-semibold text-uppercase text-muted mb-2">Groups with Access</h6>
  {% if group_bindings %}
  <ul class="list-unstyled mb-3">
    {% for binding in group_bindings %}
    <li class="d-flex justify-content-between align-items-center mb-1 small">
      <span>{{ binding.group.name }}</span>
      <span class="d-flex align-items-center gap-2">
        <span class="badge rounded-pill text-bg-secondary" style="font-size:0.65rem;">
          {{ binding.group.memberships.count }} member{{ binding.group.memberships.count|pluralize }}
        </span>
        <form hx-post="{% url 'entity_access_group_revoke' entity.pk binding.group.pk %}"
              hx-target="#entity-collaborators-panel-body"
              hx-swap="outerHTML">
          {% csrf_token %}
          <button type="submit" class="btn btn-link btn-sm text-danger p-0" title="Revoke access">
            <i class="fa-solid fa-xmark"></i>
          </button>
        </form>
      </span>
    </li>
    {% endfor %}
  </ul>
  {% else %}
  <p class="text-muted small mb-3">No groups.</p>
  {% endif %}
  {% endif %}

  <hr class="my-5">
  <a href="{% url 'access_group_list' %}" class="small text-muted">
    <i class="fa-solid fa-arrow-right me-1"></i>Manage your groups
  </a>

</div>
```

- [ ] **Step 9: Add `.proj-info-table` CSS to `domain.css`**

Write `pipes/domain/static/css/domain.css`:

```css
.proj-info-table td {
  font-size: 0.875rem;
  vertical-align: middle;
  border-color: #dee2e6 !important;
}

.proj-info-table td.section-header {
  height: 6rem;
  vertical-align: bottom;
  padding-bottom: 0.5rem;
}
```

- [ ] **Step 10: Update `views/__init__.py` and `urls.py`**

Updated `pipes/domain/views/__init__.py`:

```python
from .EntityAccessGroupAddView import EntityAccessGroupAddView
from .EntityAccessGroupRevokeView import EntityAccessGroupRevokeView
from .EntityContextMixin import EntityContextMixin
from .EntityListView import EntityListView
from .EntityOverviewView import EntityOverviewView
from .EntityPipelineView import EntityPipelineView
from .EntityTimelineView import EntityTimelineView
```

Updated `pipes/domain/urls.py`:

```python
from django.urls import path

from pipes.domain.views import (
    EntityAccessGroupAddView,
    EntityAccessGroupRevokeView,
    EntityListView,
    EntityOverviewView,
    EntityPipelineView,
    EntityTimelineView,
)

urlpatterns = [
    path("workspace/entities/<str:family>/<str:kind>/",
         EntityListView.as_view(), name="entity_list"),
    path("entity/<int:pk>/overview/",
         EntityOverviewView.as_view(), name="entity_overview"),
    path("entity/<int:pk>/pipeline/",
         EntityPipelineView.as_view(), name="entity_pipeline"),
    path("entity/<int:pk>/timeline/",
         EntityTimelineView.as_view(), name="entity_timeline"),
    path("entity/<int:pk>/access/group/add/",
         EntityAccessGroupAddView.as_view(), name="entity_access_group_add"),
    path("entity/<int:pk>/access/group/<int:gid>/revoke/",
         EntityAccessGroupRevokeView.as_view(), name="entity_access_group_revoke"),
]
```

- [ ] **Step 11: Run tests**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_entity_overview_view pipes.domain.tests.test_entity_access_group_views --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 12: Commit**

```bash
git add pipes/domain/views/EntityOverviewView.py pipes/domain/views/EntityAccessGroupAddView.py \
        pipes/domain/views/EntityAccessGroupRevokeView.py pipes/domain/views/__init__.py \
        pipes/domain/urls.py \
        pipes/domain/templates/entity-overview.html \
        pipes/domain/templates/partials/entity-collaborators.html \
        pipes/domain/static/css/domain.css \
        pipes/domain/tests/test_entity_overview_view.py \
        pipes/domain/tests/test_entity_access_group_views.py
git commit -m "feat(domain): add EntityOverviewView and access group views"
```

---

### Task 6: `EntityAttributeListView` + `entity-left-sidebar.html` + `entity-attribute-list.html`

**Files:**
- Create: `pipes/domain/views/EntityAttributeListView.py`
- Modify: `pipes/domain/views/__init__.py`
- Modify: `pipes/domain/urls.py`
- Create: `pipes/domain/tests/test_entity_attribute_list_view.py`
- Replace: `pipes/domain/templates/entity-left-sidebar.html`
- Create: `pipes/domain/templates/entity-attribute-list.html`

- [ ] **Step 1: Write failing tests**

Create `pipes/domain/tests/test_entity_attribute_list_view.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.domain.models import Entity, EntityVersion


def make_entity_with_milestones(user, milestones):
    e = Entity.objects.create(family='default', kind='project', name='Test', created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': 'Test',
            'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'},
            'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
            'milestones': milestones,
        },
    )
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class EntityAttributeListViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.url = reverse('entity_attribute_list',
                           kwargs={'family': 'default', 'kind': 'project', 'attr': 'milestones'})
        self.client.force_login(self.user)

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_collects_milestones_from_accessible_entities(self):
        ms = [{'name': 'M1', 'date': '2025-06-01', 'description': 'First'}]
        e = make_entity_with_milestones(self.user, ms)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role
        )
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        items = response.context['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['name'], 'M1')
        self.assertEqual(items[0]['entity_name'], 'Test')

    def test_no_milestones_returns_empty_items(self):
        e = make_entity_with_milestones(self.user, [])
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role
        )
        response = self.client.get(self.url)
        self.assertEqual(response.context['items'], [])

    def test_inaccessible_entity_not_included(self):
        other = User.objects.create_user(username='other', password='pass')
        ms = [{'name': 'Hidden', 'date': '2025-07-01', 'description': ''}]
        make_entity_with_milestones(other, ms)  # no binding for self.user
        response = self.client.get(self.url)
        self.assertEqual(response.context['items'], [])
```

- [ ] **Step 2: Run test to verify failure**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_entity_attribute_list_view --settings pipes.settings.local
```

Expected: FAIL — URL not registered.

- [ ] **Step 3: Implement `EntityAttributeListView`**

Write `pipes/domain/views/EntityAttributeListView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.views.generic import TemplateView

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.domain.models import Entity


class EntityAttributeListView(LoginRequiredMixin, TemplateView):
    template_name = 'entity-attribute-list.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        family = self.kwargs['family']
        kind = self.kwargs['kind']
        attr = self.kwargs['attr']

        entities = self._accessible_entities(self.request.user, family, kind)
        items = []
        for entity in entities:
            v = entity.current_version
            if not v:
                continue
            for item in v.metadata.get(attr, []):
                enriched = dict(item)
                enriched['entity_pk'] = entity.pk
                enriched['entity_name'] = v.metadata.get('name', entity.name)
                items.append(enriched)

        context['items'] = items
        context['family'] = family
        context['kind'] = kind
        context['attr'] = attr
        return context

    def _accessible_entities(self, user, family, kind):
        if user.is_superuser:
            return Entity.objects.filter(family=family, kind=kind)

        ct = ContentType.objects.get_for_model(Entity)
        direct_ids = UserResourceBinding.objects.filter(
            user=user, content_type=ct,
        ).values_list('object_id', flat=True)

        group_ids = GroupResourceBinding.objects.filter(
            content_type=ct,
            group__memberships__user=user,
        ).values_list('object_id', flat=True)

        return Entity.objects.filter(
            family=family, kind=kind,
        ).filter(
            Q(pk__in=direct_ids) | Q(pk__in=group_ids)
        ).distinct()
```

- [ ] **Step 4: Create `entity-attribute-list.html` template**

This template handles any attr (milestones, etc.). It renders a generic items table.

Create `pipes/domain/templates/entity-attribute-list.html`:

```html
{% extends "base.html" %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'workspace' %}">Workspace</a></li>
      <li class="breadcrumb-item active" aria-current="page">{{ attr|capfirst }}</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "workspace-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid mt-4">

  <div class="mb-3">
    <div class="d-flex align-items-center mb-1">
      <i class="fa-solid fa-flag me-2" style="color:#7DA544;"></i>
      <h2 class="h5 mb-0 fw-semibold">{{ attr|capfirst }}</h2>
    </div>
    <p class="text-muted small mb-0">{{ attr|capfirst }} across your accessible {{ kind }}s.</p>
  </div>

  {% if items %}
    <div class="card border-0 shadow-sm mb-5">
      <div class="table-responsive">
        <table class="table table-hover k-table mb-0">
          <thead>
            <tr>
              <th>Name</th>
              <th>{{ kind|capfirst }}</th>
              <th>Description</th>
              <th>Date</th>
            </tr>
          </thead>
          <tbody>
            {% for item in items %}
            <tr>
              <td class="fw-semibold">{{ item.name|default:"—" }}</td>
              <td>
                <a href="{% url 'entity_overview' item.entity_pk %}" class="text-decoration-none">{{ item.entity_name }}</a>
              </td>
              <td class="text-muted">{{ item.description|default:"—" }}</td>
              <td>
                {% if item.date %}
                <span class="badge bg-warning text-dark">{{ item.date|slice:":10" }}</span>
                {% else %}—{% endif %}
              </td>
            </tr>
            {% endfor %}
          </tbody>
        </table>
      </div>
    </div>
  {% else %}
    <div class="text-center py-5 card border-0 shadow-sm">
      <i class="fa-regular fa-flag text-muted" style="font-size:3rem;"></i>
      <p class="fw-semibold mt-3 mb-1">No {{ attr }} found</p>
      <p class="text-muted mb-0 small">{{ attr|capfirst }} set in your {{ kind }}s will appear here.</p>
    </div>
  {% endif %}

</div>
{% endblock content %}
```

- [ ] **Step 5: Replace `entity-left-sidebar.html` with the generic nav_items version**

Replace `pipes/domain/templates/entity-left-sidebar.html`:

```html
<div class="p-2 small">
  <h5 class="ps-3 mb-3 left-sidebar-section-title">
    Current {{ entity.kind|default:"Entity"|capfirst }}
  </h5>
  <ul class="nav nav-pills flex-column">
    {% if entity %}
    <li class="nav-item mb-1">
      <a href="{% url 'entity_overview' entity.pk %}" class="nav-link {% if request.resolver_match.url_name == 'entity_overview' %}active{% endif %}" title="Overview" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-house"></i><span class="nav-label">Overview</span>
      </a>
    </li>
    <li class="nav-item mb-1">
      <a href="{% url 'entity_pipeline' entity.pk %}?k={{ entity.pk }}" class="nav-link {% if request.resolver_match.url_name == 'entity_pipeline' %}active{% endif %}" title="Pipeline" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-sitemap"></i><span class="nav-label">Pipeline</span>
      </a>
    </li>
    <li class="nav-item mb-1">
      <a href="{% url 'entity_timeline' entity.pk %}?k={{ entity.pk }}" class="nav-link {% if request.resolver_match.url_name == 'entity_timeline' %}active{% endif %}" title="Timeline" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-regular fa-calendar-days"></i><span class="nav-label">Timeline</span>
      </a>
    </li>
    {% endif %}
  </ul>
</div>
```

- [ ] **Step 6: Update `views/__init__.py` and `urls.py`**

Updated `pipes/domain/views/__init__.py`:

```python
from .EntityAccessGroupAddView import EntityAccessGroupAddView
from .EntityAccessGroupRevokeView import EntityAccessGroupRevokeView
from .EntityAttributeListView import EntityAttributeListView
from .EntityContextMixin import EntityContextMixin
from .EntityListView import EntityListView
from .EntityOverviewView import EntityOverviewView
from .EntityPipelineView import EntityPipelineView
from .EntityTimelineView import EntityTimelineView
```

Updated `pipes/domain/urls.py`:

```python
from django.urls import path
from django.views.generic import RedirectView

from pipes.domain.views import (
    EntityAccessGroupAddView,
    EntityAccessGroupRevokeView,
    EntityAttributeListView,
    EntityListView,
    EntityOverviewView,
    EntityPipelineView,
    EntityTimelineView,
)

urlpatterns = [
    path("workspace/entities/<str:family>/<str:kind>/",
         EntityListView.as_view(), name="entity_list"),
    path("workspace/entities/<str:family>/<str:kind>/<str:attr>/",
         EntityAttributeListView.as_view(), name="entity_attribute_list"),
    path("entity/<int:pk>/overview/",
         EntityOverviewView.as_view(), name="entity_overview"),
    path("entity/<int:pk>/pipeline/",
         EntityPipelineView.as_view(), name="entity_pipeline"),
    path("entity/<int:pk>/timeline/",
         EntityTimelineView.as_view(), name="entity_timeline"),
    path("entity/<int:pk>/access/group/add/",
         EntityAccessGroupAddView.as_view(), name="entity_access_group_add"),
    path("entity/<int:pk>/access/group/<int:gid>/revoke/",
         EntityAccessGroupRevokeView.as_view(), name="entity_access_group_revoke"),
    # Backwards-compat redirects — keep old URL names working
    path("workspace/projects/",
         RedirectView.as_view(pattern_name='entity_list', permanent=False),
         kwargs={'family': 'default', 'kind': 'project'},
         name="project_list"),
    path("workspace/milestones/",
         RedirectView.as_view(pattern_name='entity_attribute_list', permanent=False),
         kwargs={'family': 'default', 'kind': 'project', 'attr': 'milestones'},
         name="milestone_list"),
]
```

- [ ] **Step 7: Run tests**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_entity_attribute_list_view --settings pipes.settings.local
```

Expected: all 4 tests pass.

- [ ] **Step 8: Commit**

```bash
git add pipes/domain/views/EntityAttributeListView.py pipes/domain/views/__init__.py \
        pipes/domain/urls.py \
        pipes/domain/templates/entity-left-sidebar.html \
        pipes/domain/templates/entity-attribute-list.html \
        pipes/domain/tests/test_entity_attribute_list_view.py
git commit -m "feat(domain): add EntityAttributeListView, entity-left-sidebar, redirect compatibility"
```

---

### Task 7: Update external callers + `AccessRoleListView`

**Files:**
- Modify: `pipes/workspace/views/WorkspaceView.py`
- Modify: `pipes/access/views/AccessRoleListView.py`
- Modify: `pipes/docs/registry.py`
- Modify: `pipes/configs/templates/config-record-create.html`
- Modify: `pipes/workspace/templates/workspace.html`

The goal is to switch all references from `Project` / `ProjectContextMixin` to `Entity` / `EntityContextMixin` so the `project` app can be removed.

- [ ] **Step 1: Update `WorkspaceView.py`**

Replace the entire content of `pipes/workspace/views/WorkspaceView.py`:

```python
from datetime import datetime

from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.utils import timezone
from django.utils.timezone import make_aware
from django.views.generic import TemplateView

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.docs.models import SideDoc
from pipes.domain.models import Entity, EntityVersion


class WorkspaceView(LoginRequiredMixin, TemplateView):
    template_name = "workspace.html"
    doc_page_slug = "workspace"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["doc_page"] = SideDoc.objects.live().filter(slug=self.doc_page_slug).first()

        user = self.request.user
        projects = self._accessible_projects(user)

        context["total_projects"] = projects.count()

        recent_cutoff = timezone.now() - timezone.timedelta(days=7)
        context["recent_updates_count"] = projects.filter(created_at__gte=recent_cutoff).count()
        context["recent_projects"] = projects.order_by('-created_at')[:5]

        context.update(self._milestones_context(projects))
        return context

    def _accessible_projects(self, user):
        if user.is_superuser:
            return Entity.objects.filter(family='default', kind='project')

        ct = ContentType.objects.get_for_model(Entity)
        direct_ids = UserResourceBinding.objects.filter(
            user=user, content_type=ct,
        ).values_list('object_id', flat=True)

        group_ids = GroupResourceBinding.objects.filter(
            content_type=ct,
            group__memberships__user=user,
        ).values_list('object_id', flat=True)

        return Entity.objects.filter(
            family='default', kind='project',
        ).filter(
            Q(pk__in=direct_ids) | Q(pk__in=group_ids)
        ).distinct()

    def _milestones_context(self, projects):
        now = timezone.now()
        upcoming = []
        for entity in projects:
            v = entity.current_version
            if not v:
                continue
            for ms in v.metadata.get('milestones', []):
                raw_date = ms.get('date')
                if not raw_date:
                    continue
                if isinstance(raw_date, str):
                    try:
                        ms_date = datetime.fromisoformat(raw_date)
                        if ms_date.tzinfo is None:
                            ms_date = make_aware(ms_date)
                    except (ValueError, TypeError):
                        continue
                else:
                    ms_date = raw_date
                if ms_date >= now:
                    upcoming.append({
                        'name': ms.get('name', ''),
                        'date': ms_date,
                        'project_name': v.metadata.get('name', entity.name),
                        'project_pk': entity.pk,
                    })

        upcoming.sort(key=lambda m: m['date'])
        return {
            'upcoming_milestones': upcoming[:5],
            'upcoming_milestones_count': len(upcoming),
        }
```

- [ ] **Step 2: Update `AccessRoleListView.py`**

Replace the entire content of `pipes/access/views/AccessRoleListView.py`:

```python
from django.views.generic import TemplateView

from pipes.domain.views.EntityContextMixin import EntityContextMixin


class AccessRoleListView(EntityContextMixin, TemplateView):
    template_name = "access-role-list.html"
```

- [ ] **Step 3: Update `docs/registry.py`**

Replace the entire content of `pipes/docs/registry.py`:

```python
from pipes.registry.default.schemas import ProjectSchemaV1


SCHEMA_REGISTRY = {
    'project': {
        'pydantic_model': ProjectSchemaV1,
        'display_name': 'Project',
        'description': 'Schema for project data structure.',
    },
}
```

- [ ] **Step 4: Update `config-record-create.html` — replace `linked_project` with `linked_entity`**

In `pipes/configs/templates/config-record-create.html`, change lines 48–52 from:

```html
      {% if linked_project %}
      <a href="{% url 'project_overview' linked_project.pk %}" class="btn" style="background-color:#0079C2;color:#fff;">
        <i class="fa-solid fa-arrow-right me-1"></i>Go to Project
      </a>
      {% endif %}
```

To:

```html
      {% if linked_entity %}
      <a href="{% url 'entity_overview' linked_entity.pk %}" class="btn" style="background-color:#0079C2;color:#fff;">
        <i class="fa-solid fa-arrow-right me-1"></i>Go to Entity
      </a>
      {% endif %}
```

- [ ] **Step 5: Update `ConfigRecordCreateView.py` to pass `linked_entity`**

In `pipes/configs/views/ConfigRecordCreateView.py`, find the `get_context_data` or context-building section. Add `linked_entity` context when a submitted record has entities. The view already creates `Entity` on submit. We need to expose the first linked entity to the template.

Find where context is built in `ConfigRecordCreateView` (specifically where `linked_project` was/would be set) and add:

```python
# Expose the first linked entity if the record has been submitted
if record and record.status == ConfigRecord.Status.SUBMITTED:
    ctx['linked_entity'] = record.entities.first()
```

**Note:** First read the current `ConfigRecordCreateView.py` to find the exact context-building location before making this edit.

- [ ] **Step 6: Update `workspace.html` — replace `project_overview` with `entity_overview`**

In `pipes/workspace/templates/workspace.html`:

Line 114 — change:
```html
                  <a href="{% url 'project_overview' project.pk %}" class="project-item text-decoration-none">
```
to:
```html
                  <a href="{% url 'entity_overview' project.pk %}" class="project-item text-decoration-none">
```

Line 173 — change:
```html
                  <a href="{% url 'project_overview' ms.project_pk %}" class="milestone-item text-decoration-none">
```
to:
```html
                  <a href="{% url 'entity_overview' ms.project_pk %}" class="milestone-item text-decoration-none">
```

Also update the `recent_projects` loop: `project.metadata.name` → `project.current_version.metadata.name`, `project.metadata.title` → `project.current_version.metadata.title`, and `project.updated_at` → `project.created_at` (Entity has no `updated_at`).

- [ ] **Step 7: Run full test suite**

```bash
docker compose exec app python manage.py test pipes.workspace pipes.access pipes.docs pipes.configs --settings pipes.settings.local
```

Expected: all pass.

- [ ] **Step 8: Commit**

```bash
git add pipes/workspace/views/WorkspaceView.py \
        pipes/access/views/AccessRoleListView.py \
        pipes/docs/registry.py \
        pipes/configs/templates/config-record-create.html \
        pipes/configs/views/ConfigRecordCreateView.py \
        pipes/workspace/templates/workspace.html
git commit -m "feat(domain): update external callers to use Entity instead of Project"
```

---

### Task 8: Delete `pipes.project` app

This task has no tests to write — it's deletion + a table-drop migration.

**Files:**
- Modify: `pipes/settings/base.py` — remove `pipes.project`
- Modify: `pipes/urls.py` — remove `include("pipes.project.urls")`
- Create: `pipes/domain/migrations/0008_drop_pipes_projects_table.py`
- Delete: `pipes/project/` directory

- [ ] **Step 1: Remove `pipes.project` from INSTALLED_APPS**

In `pipes/settings/base.py`, remove `"pipes.project"` from the `INSTALLED_APPS` list.

- [ ] **Step 2: Remove `pipes.project.urls` from root URLs**

In `pipes/urls.py`, remove the line:
```python
path("", include("pipes.project.urls")),
```

- [ ] **Step 3: Create RunSQL migration to drop `pipes_projects` table**

Create `pipes/domain/migrations/0008_drop_pipes_projects_table.py`:

```python
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('domain', '0007_entity_is_active_is_public'),
    ]

    operations = [
        migrations.RunSQL(
            sql='DROP TABLE IF EXISTS pipes_projects CASCADE;',
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
```

- [ ] **Step 4: Apply migration**

```bash
docker compose exec app python manage.py migrate domain --settings pipes.settings.local
```

Expected: runs `DROP TABLE IF EXISTS pipes_projects CASCADE`.

- [ ] **Step 5: Delete the `pipes/project/` directory**

```bash
rm -rf pipes/project/
```

- [ ] **Step 6: Run the full test suite**

```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local
```

Expected: all tests pass. No reference to `pipes.project` anywhere.

- [ ] **Step 7: Commit**

```bash
git add -A
git commit -m "feat(domain): delete pipes.project app, drop pipes_projects table"
```

---

### Task 9: Move `test_deletion_note.py` + final cleanup

**Files:**
- Move: `pipes/project/tests/test_deletion_note.py` → `pipes/domain/tests/test_deletion_note.py` (already done as part of Task 8 deletion, but verify it landed in domain)

Actually, since we deleted `pipes/project/` in Task 8, the test needs to live in `pipes/domain/tests/` **before** deletion. Do this in this task to ensure it's preserved.

- [ ] **Step 1: Copy test before deletion (do this BEFORE Task 8 Step 5)**

**Important:** This step must happen before `rm -rf pipes/project/`. Add to `pipes/domain/tests/test_deletion_note.py` the content from `pipes/project/tests/test_deletion_note.py`. The content already uses `Entity` and `ConfigRecord` — no changes needed:

```python
from django.contrib.auth.models import User
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from pipes.access.models import AccessRole
from pipes.configs.models import ConfigRecord
from pipes.domain.models import Entity


class ConfigDeletionNoteViaEntityDeleteTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.user = User.objects.create_user(username='tester', password='pass')

    def test_deleting_entity_writes_note_on_submitted_config_when_it_was_last(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.SUBMITTED,
        )
        entity = Entity.objects.create(family='default', kind='project', name='MyProj')
        config.entities.add(entity)
        entity.delete()
        config.refresh_from_db()
        self.assertIsNotNone(config.note)
        self.assertIn('deleted', config.note)

    def test_submitted_config_with_live_entities_cannot_be_deleted(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.SUBMITTED,
        )
        entity = Entity.objects.create(family='default', kind='project', name='MyProj')
        config.entities.add(entity)
        with self.assertRaises(ProtectedError):
            config.delete()

    def test_submitted_config_deletable_after_all_entities_removed(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user,
            status=ConfigRecord.Status.SUBMITTED,
        )
        entity = Entity.objects.create(family='default', kind='project', name='MyProj')
        config.entities.add(entity)
        entity.delete()
        config.refresh_from_db()
        config.delete()
        self.assertFalse(ConfigRecord.objects.filter(pk=config.pk).exists())
```

- [ ] **Step 2: Run the deletion note tests**

```bash
docker compose exec app python manage.py test pipes.domain.tests.test_deletion_note --settings pipes.settings.local
```

Expected: all 3 pass.

- [ ] **Step 3: Run full test suite one final time**

```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local
```

Expected: green across the board.

- [ ] **Step 4: Commit**

```bash
git add pipes/domain/tests/test_deletion_note.py
git commit -m "test(domain): move test_deletion_note from project app to domain"
```

---

## Self-Review

**Spec coverage check:**

- Part 1 (is_active/is_public): Task 1 ✅
- Part 2 (registry.json + ValidatorEntry + sync_validators): Task 2 ✅
- Part 3 (EntityListView, EntityOverviewView, EntityContextMixin, EntityAttributeListView, EntityPipelineView, EntityTimelineView, EntityAccessGroupAdd/Revoke): Tasks 3–6 ✅
- Part 4 (URLs + redirect shims for project_list/milestone_list): Task 6 ✅
- Part 5 (templates entity-list, entity-overview, entity-left-sidebar, entity-attribute-list, entity-pipeline, entity-timeline, partials/entity-collaborators, domain.css): Tasks 3–5 ✅
- Part 6 (external callers: WorkspaceView, AccessRoleListView, docs/registry.py, config-record-create.html, workspace.html): Task 7 ✅
- Part 7 (Delete pipes.project): Task 8 ✅
- Part 8 (tests moved/rewritten): Task 9 + tests in Tasks 4–6 ✅

**Type consistency check:** All views import `Entity` from `pipes.domain.models`. All access helpers use `Entity` ContentType. Templates use `entity.current_version.metadata.*` for all metadata fields. `EntityContextMixin.get_entity()` returns `Entity` and sets `context['entity']` (used consistently in pipeline/timeline templates).

**Critical ordering note:** Task 9 Step 1 (copy `test_deletion_note.py`) must happen before Task 8 Step 5 (`rm -rf pipes/project/`). The plan tasks are numbered 1–9 and should be executed in order — this ordering is preserved.
