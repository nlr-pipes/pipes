# Dataset Views Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add dataset list (project-scoped with ancestry context), detail (full ancestry URL), and delete views, plus wire the left sidebar Datasets link.

**Architecture:** Three views mirror the `ProjectModelRun*` pattern. `ProjectDatasetListView` fetches all datasets via `downstream(project)` and resolves each dataset's ancestry (model_run→model→project_run) by walking upstream relationships. `ProjectDatasetDetailView` loads the full chain from URL kwargs. `ProjectDatasetDeleteView` cascades via `downstream(dataset)`. Two new templates, three URL patterns, one sidebar update.

**Tech Stack:** Django class-based views, Django templates, Bootstrap 5, `downstream()` CTE utility, `EntityRelationship` direct queries for ancestry.

## Global Constraints

- Run tests with: `docker compose exec app python manage.py test <path> --settings pipes.settings.local`
- Do not use `.venv` or pyenv — tests run in Docker
- URL names: `project_dataset_list`, `project_dataset_detail`, `project_dataset_delete`
- URL patterns: `/project/<pk>/datasets/`, `/project/<project_pk>/runs/<run_pk>/models/<model_pk>/model-runs/<model_run_pk>/datasets/<ds_pk>/`, same + `/delete/`
- RBAC: Viewer (min_level=1) for list/detail, Admin (min_level=4) for delete — checked on **project** entity
- Ancestry walk labels: `produced` (model_run→dataset), `performs` (model→model_run), `requires` (project_run→model), `runs` (project→project_run)
- Templates go in `pipes/family/templates/` (flat, no subdirectory)
- All labels use `kind_labels` / `kind_labels_singular` from context processor

---

### Task 1: Three views + URL registration + sidebar update

**Files:**
- Create: `pipes/family/views/ProjectDatasetListView.py`
- Create: `pipes/family/views/ProjectDatasetDetailView.py`
- Create: `pipes/family/views/ProjectDatasetDeleteView.py`
- Modify: `pipes/family/views/__init__.py`
- Modify: `pipes/family/urls.py`
- Modify: `pipes/family/templates/project-left-sidebar.html`
- Create: `pipes/family/templates/project-dataset-list.html` (stub)
- Create: `pipes/family/templates/project-dataset-detail.html` (stub)
- Test: `pipes/family/tests/test_project_dataset_views.py`

**Interfaces:**
- Produces: URL names `project_dataset_list`, `project_dataset_detail`, `project_dataset_delete`
- Produces: `ProjectDatasetListView` passes `{'entity': project, 'datasets': [...], 'list_url': ...}` — each dataset dict has `entity`, `name`, `version`, `data_format`, `project_run`, `model`, `model_run`
- Produces: `ProjectDatasetDetailView` passes `{'entity': project, 'run_entity': project_run, 'model_entity': model, 'model_run_entity': model_run, 'ds_entity': dataset, 'ds_meta': dict, 'list_url': ...}`

- [ ] **Step 1: Write failing tests**

Create `pipes/family/tests/test_project_dataset_views.py`:

```python
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from django.contrib.contenttypes.models import ContentType


def make_entity(family, kind, name, user, metadata=None):
    e = Entity.objects.create(family=family, kind=kind, name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata=metadata or {'name': name},
    )
    return e


class ProjectDatasetViewsTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u1', password='pass')
        self.client.force_login(self.user)
        role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.project = make_entity('default', 'project', 'proj1', self.user,
            metadata={'name': 'proj1', 'title': 'P', 'scheduled_start': '2025-01-01',
                      'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}})
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(user=self.user, content_type=ct,
            object_id=self.project.pk, role=role)

        self.project_run = make_entity('default', 'project_run', 'run1', self.user,
            metadata={'name': 'run1', 'description': 'r',
                      'scheduled_start': '2025-03-01', 'scheduled_end': '2025-09-30'})
        self.model = make_entity('default', 'model', 'dsgrid', self.user,
            metadata={'name': 'dsgrid', 'type': 'Demand', 'description': 'd',
                      'modeling_team': 't', 'scheduled_start': '2025-03-01',
                      'scheduled_end': '2025-04-30'})
        self.model_run = make_entity('default', 'model_run', 'mr1', self.user,
            metadata={'name': 'mr1', 'description': 'run1', 'version': '1.0'})
        self.dataset = make_entity('default', 'dataset', 'ds1', self.user,
            metadata={'name': 'ds1', 'description': 'dataset1', 'version': '1.0',
                      'scenarios': [], 'registration_author': {'email': 'a@b.com'},
                      'source_code': {'location': ''}})

        EntityRelationship.objects.create(source=self.project, target=self.project_run,
            label='runs', created_by=self.user)
        EntityRelationship.objects.create(source=self.project_run, target=self.model,
            label='requires', created_by=self.user)
        EntityRelationship.objects.create(source=self.model, target=self.model_run,
            label='performs', created_by=self.user)
        EntityRelationship.objects.create(source=self.model_run, target=self.dataset,
            label='produced', created_by=self.user)

    def test_list_get_200(self):
        url = reverse('project_dataset_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_list_shows_dataset(self):
        url = reverse('project_dataset_list', kwargs={'pk': self.project.pk})
        response = self.client.get(url)
        self.assertContains(response, 'ds1')

    def test_detail_get_200(self):
        url = reverse('project_dataset_detail', kwargs={
            'project_pk': self.project.pk,
            'run_pk': self.project_run.pk,
            'model_pk': self.model.pk,
            'model_run_pk': self.model_run.pk,
            'ds_pk': self.dataset.pk,
        })
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_delete_removes_entity(self):
        url = reverse('project_dataset_delete', kwargs={
            'project_pk': self.project.pk,
            'run_pk': self.project_run.pk,
            'model_pk': self.model.pk,
            'model_run_pk': self.model_run.pk,
            'ds_pk': self.dataset.pk,
        })
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Entity.objects.filter(pk=self.dataset.pk).exists())

    def test_unauthenticated_redirects(self):
        self.client.logout()
        url = reverse('project_dataset_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 302)
```

- [ ] **Step 2: Run to verify failure**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_dataset_views --settings pipes.settings.local
```

Expected: `NoReverseMatch: Reverse for 'project_dataset_list' not found`

- [ ] **Step 3: Create ProjectDatasetListView**

Create `pipes/family/views/ProjectDatasetListView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.domain.utils import downstream


class ProjectDatasetListView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied

        dataset_entities = list(
            downstream(project)
            .filter(kind='dataset')
            .prefetch_related(
                Prefetch('versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions')
            )
        )

        # Bulk-fetch ancestry for all datasets via relationship walk
        ds_ids = [d.pk for d in dataset_entities]

        # produced: model_run → dataset
        model_run_by_ds = {}
        for rel in EntityRelationship.objects.filter(
            target_id__in=ds_ids, label='produced'
        ).select_related('source'):
            model_run_by_ds[rel.target_id] = rel.source

        model_run_ids = [e.pk for e in model_run_by_ds.values()]

        # performs: model → model_run
        model_by_run = {}
        for rel in EntityRelationship.objects.filter(
            target_id__in=model_run_ids, label='performs'
        ).select_related('source'):
            model_by_run[rel.target_id] = rel.source

        model_ids = [e.pk for e in model_by_run.values()]

        # requires: project_run → model
        project_run_by_model = {}
        for rel in EntityRelationship.objects.filter(
            target_id__in=model_ids, label='requires'
        ).select_related('source'):
            project_run_by_model[rel.target_id] = rel.source

        datasets = []
        for d in dataset_entities:
            meta = d.current_versions[0].metadata if d.current_versions else {}
            model_run = model_run_by_ds.get(d.pk)
            model = model_by_run.get(model_run.pk) if model_run else None
            project_run = project_run_by_model.get(model.pk) if model else None
            datasets.append({
                'entity': d,
                'name': meta.get('name', d.name),
                'version': meta.get('version', ''),
                'data_format': meta.get('data_format', ''),
                'model_run': model_run,
                'model': model,
                'project_run': project_run,
            })
        datasets.sort(key=lambda x: x['name'])

        return render(request, 'project-dataset-list.html', {
            'entity': project,
            'datasets': datasets,
            'list_url': reverse('project_list'),
            'family': project.family,
            'kind': project.kind,
        })
```

- [ ] **Step 4: Create ProjectDatasetDetailView**

Create `pipes/family/views/ProjectDatasetDetailView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity
from pipes.domain.utils import downstream


class ProjectDatasetDetailView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied

        project_run = get_object_or_404(
            downstream(project).filter(kind='project_run'),
            pk=kwargs['run_pk'],
        )
        model = get_object_or_404(
            downstream(project).filter(kind='model'),
            pk=kwargs['model_pk'],
        )
        model_run = get_object_or_404(
            Entity.objects.filter(
                pk__in=model.outgoing_relationships.filter(label='performs').values_list('target_id', flat=True),
                kind='model_run',
            ),
            pk=kwargs['model_run_pk'],
        )
        dataset = get_object_or_404(
            Entity.objects.filter(
                pk__in=model_run.outgoing_relationships.filter(label='produced').values_list('target_id', flat=True),
                kind='dataset',
            ),
            pk=kwargs['ds_pk'],
        )

        ds_meta = dataset.current_version.metadata if dataset.current_version else {}

        return render(request, 'project-dataset-detail.html', {
            'entity': project,
            'run_entity': project_run,
            'model_entity': model,
            'model_run_entity': model_run,
            'ds_entity': dataset,
            'ds_meta': ds_meta,
            'list_url': reverse('project_list'),
            'family': project.family,
            'kind': project.kind,
        })
```

- [ ] **Step 5: Create ProjectDatasetDeleteView**

Create `pipes/family/views/ProjectDatasetDeleteView.py`:

```python
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity, EntityRelationship
from pipes.domain.utils import downstream


class ProjectDatasetDeleteView(LoginRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=4):
            raise PermissionDenied

        dataset = get_object_or_404(Entity, pk=kwargs['ds_pk'], kind='dataset')
        name = dataset.current_version.metadata.get('name', dataset.name) if dataset.current_version else dataset.name

        with transaction.atomic():
            descendants = downstream(dataset)
            all_ids = list(descendants.values_list('pk', flat=True)) + [dataset.pk]
            EntityRelationship.objects.filter(
                Q(source_id__in=all_ids) | Q(target_id__in=all_ids)
            ).delete()
            Entity.objects.filter(pk__in=all_ids).delete()

        messages.success(request, f'"{name}" deleted.')
        return redirect(reverse('project_dataset_list', kwargs={'pk': project.pk}))
```

- [ ] **Step 6: Export from __init__**

In `pipes/family/views/__init__.py`, add:

```python
from .ProjectDatasetListView import ProjectDatasetListView
from .ProjectDatasetDetailView import ProjectDatasetDetailView
from .ProjectDatasetDeleteView import ProjectDatasetDeleteView
```

- [ ] **Step 7: Register URLs**

In `pipes/family/urls.py`, add imports and three paths after the dataset-related entries:

```python
from pipes.family.views import (
    ...
    ProjectDatasetListView,
    ProjectDatasetDetailView,
    ProjectDatasetDeleteView,
)
```

Add paths:

```python
    path("project/<int:pk>/datasets/",
         ProjectDatasetListView.as_view(), name="project_dataset_list"),
    path("project/<int:project_pk>/runs/<int:run_pk>/models/<int:model_pk>/model-runs/<int:model_run_pk>/datasets/<int:ds_pk>/",
         ProjectDatasetDetailView.as_view(), name="project_dataset_detail"),
    path("project/<int:project_pk>/runs/<int:run_pk>/models/<int:model_pk>/model-runs/<int:model_run_pk>/datasets/<int:ds_pk>/delete/",
         ProjectDatasetDeleteView.as_view(), name="project_dataset_delete"),
```

- [ ] **Step 8: Create stub templates**

Create `pipes/family/templates/project-dataset-list.html`:

```html
{% extends "base.html" %}
{% block content %}
<div class="container-fluid px-4 my-4">
  <h4>{{ kind_labels.dataset|default:"Datasets" }}</h4>
  {% for ds in datasets %}<p>{{ ds.name }}</p>{% endfor %}
</div>
{% endblock %}
```

Create `pipes/family/templates/project-dataset-detail.html`:

```html
{% extends "base.html" %}
{% block content %}
<div class="container-fluid px-4 my-4">
  <h4>{{ ds_meta.name|default:ds_entity.name }}</h4>
</div>
{% endblock %}
```

- [ ] **Step 9: Wire left sidebar Datasets link**

In `pipes/family/templates/project-left-sidebar.html`, replace the Datasets `href="#"` with the real URL:

```html
      <a href="{% url 'project_dataset_list' entity.pk %}" class="nav-link {% if request.resolver_match.url_name == 'project_dataset_list' or request.resolver_match.url_name == 'project_dataset_detail' %}active{% endif %}" title="{{ kind_labels.dataset|default:'Datasets' }}" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-table-list"></i><span class="nav-label">{{ kind_labels.dataset|default:"Datasets" }}</span>
      </a>
```

- [ ] **Step 10: Run tests**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_dataset_views --settings pipes.settings.local
```

Expected: all 5 tests pass.

- [ ] **Step 11: Commit**

```bash
git add pipes/family/views/ProjectDatasetListView.py \
        pipes/family/views/ProjectDatasetDetailView.py \
        pipes/family/views/ProjectDatasetDeleteView.py \
        pipes/family/views/__init__.py \
        pipes/family/urls.py \
        pipes/family/templates/project-dataset-list.html \
        pipes/family/templates/project-dataset-detail.html \
        pipes/family/templates/project-left-sidebar.html \
        pipes/family/tests/test_project_dataset_views.py
git commit -m "feat: add ProjectDatasetListView, DetailView, DeleteView with URLs and sidebar link"
```

---

### Task 2: Full templates

**Files:**
- Modify: `pipes/family/templates/project-dataset-list.html` (replace stub)
- Modify: `pipes/family/templates/project-dataset-detail.html` (replace stub)

**Interfaces:**
- Consumes: `project_dataset_list`, `project_dataset_detail`, `project_dataset_delete` URL names from Task 1
- Consumes list context: `entity` (project), `datasets` list of dicts (entity, name, version, data_format, project_run, model, model_run)
- Consumes detail context: `entity`, `run_entity`, `model_entity`, `model_run_entity`, `ds_entity`, `ds_meta`

- [ ] **Step 1: Write full project-dataset-list.html**

Replace stub at `pipes/family/templates/project-dataset-list.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}{{ kind_labels.dataset|default:"Datasets" }} — PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/family.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
      <li class="breadcrumb-item"><a href="{{ list_url }}">{{ kind_labels.project|default:"Projects" }}</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_overview' entity.pk %}">{{ kind_labels_singular.project|default:"Project" }}[{{ entity.pk }}]</a></li>
      <li class="breadcrumb-item active" aria-current="page">{{ kind_labels.dataset|default:"Datasets" }}</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "project-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  <div class="mb-4">
    <h4 class="mb-1 fw-semibold">{{ kind_labels.dataset|default:"Datasets" }}</h4>
    <p class="text-muted small mb-0">All {{ kind_labels.dataset|default:"datasets" }} produced under {{ kind_labels_singular.project|default:"Project" }}({{ entity.current_version.metadata.name|default:entity.name }})</p>
  </div>

  {% if datasets %}
  <div class="table-responsive">
    <table class="table k-table" style="table-layout:fixed;width:100%;">
      <colgroup>
        <col style="width:9%">
        <col style="width:16%">
        <col style="width:10%">
        <col style="width:10%">
        <col style="width:14%">
        <col style="width:14%">
        <col style="width:14%">
        <col style="width:13%">
      </colgroup>
      <thead>
        <tr>
          <th scope="col">Kind</th>
          <th scope="col">Name</th>
          <th scope="col">Version</th>
          <th scope="col">Format</th>
          <th scope="col">{{ kind_labels_singular.project_run|default:"Project Run" }}</th>
          <th scope="col">{{ kind_labels_singular.model|default:"Model" }}</th>
          <th scope="col">{{ kind_labels_singular.model_run|default:"Model Run" }}</th>
          <th scope="col">Created</th>
        </tr>
      </thead>
      <tbody>
        {% for ds in datasets %}
        <tr>
          <td class="text-muted small">{{ kind_labels_singular.dataset|default:"Dataset" }}</td>
          <td class="fw-medium text-truncate">
            {% if ds.project_run and ds.model and ds.model_run %}
            <a href="{% url 'project_dataset_detail' entity.pk ds.project_run.pk ds.model.pk ds.model_run.pk ds.entity.pk %}">{{ ds.name }}</a>
            {% else %}
            {{ ds.name }}
            {% endif %}
          </td>
          <td class="text-muted small">{{ ds.version|default:"—" }}</td>
          <td class="text-muted small text-truncate">{{ ds.data_format|default:"—" }}</td>
          <td class="text-truncate">
            {% if ds.project_run %}<a href="{% url 'project_run_detail' entity.pk ds.project_run.pk %}">{{ ds.project_run.name }}</a>{% else %}<span class="text-muted">—</span>{% endif %}
          </td>
          <td class="text-truncate">
            {% if ds.model and ds.project_run %}<a href="{% url 'project_model_detail' entity.pk ds.model.pk %}">{{ ds.model.name }}</a>{% else %}<span class="text-muted">—</span>{% endif %}
          </td>
          <td class="text-truncate">
            {% if ds.model_run and ds.model and ds.project_run %}<a href="{% url 'project_model_run_detail' entity.pk ds.model.pk ds.model_run.pk %}">{{ ds.model_run.name }}</a>{% else %}<span class="text-muted">—</span>{% endif %}
          </td>
          <td class="text-muted small">{{ ds.entity.created_at|date:"Y-m-d" }}</td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
  {% else %}
  <p class="text-muted small">No {{ kind_labels.dataset|default:"datasets" }} yet.</p>
  {% endif %}

</div>
{% endblock %}
```

- [ ] **Step 2: Write full project-dataset-detail.html**

Replace stub at `pipes/family/templates/project-dataset-detail.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}{{ ds_meta.name|default:ds_entity.name }} — PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/family.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
      <li class="breadcrumb-item"><a href="{{ list_url }}">{{ kind_labels.project|default:"Projects" }}</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_overview' entity.pk %}">{{ kind_labels_singular.project|default:"Project" }}[{{ entity.pk }}]</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_dataset_list' entity.pk %}">{{ kind_labels.dataset|default:"Datasets" }}</a></li>
      <li class="breadcrumb-item active" aria-current="page">{{ kind_labels_singular.dataset|default:"Dataset" }}[{{ ds_entity.pk }}]</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "project-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  <div class="d-flex justify-content-between align-items-start mb-4">
    <div>
      <h4 class="mb-1 fw-semibold">{{ kind_labels_singular.dataset|default:"Dataset" }}: {{ ds_meta.name|default:ds_entity.name }}</h4>
      {% if ds_meta.description %}
        <p class="text-muted small mb-0">{{ ds_meta.description }}</p>
      {% endif %}
    </div>
    <div class="dropdown">
      <button class="btn btn-sm btn-outline-secondary dropdown-toggle" type="button"
              data-bs-toggle="dropdown" aria-expanded="false">
        <i class="fa-solid fa-gear me-1 fa-sm" style="color:#0079C2;"></i>Actions
      </button>
      <ul class="dropdown-menu dropdown-menu-end shadow" style="min-width:180px;font-size:0.82rem;">
        <li><h6 class="dropdown-header text-uppercase text-danger" style="font-size:0.65rem;letter-spacing:0.05em;">Danger Zone</h6></li>
        <li>
          <a class="dropdown-item text-danger py-1" href="#"
             data-bs-toggle="modal" data-bs-target="#deleteDatasetModal">
            <i class="fa-solid fa-trash me-2 fa-sm"></i>Delete {{ kind_labels_singular.dataset|default:"Dataset" }}
          </a>
        </li>
      </ul>
    </div>
  </div>

  <div class="modal fade" id="deleteDatasetModal" tabindex="-1" aria-hidden="true">
    <div class="modal-dialog modal-dialog-centered">
      <div class="modal-content">
        <div class="modal-header">
          <h6 class="modal-title">
            <i class="fa-solid fa-triangle-exclamation me-2 text-danger"></i>Delete {{ kind_labels_singular.dataset|default:"Dataset" }}
          </h6>
          <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
        </div>
        <div class="modal-body small">
          Are you sure you want to delete <strong>{{ ds_meta.name|default:ds_entity.name }}</strong>? This action cannot be undone.
        </div>
        <div class="modal-footer">
          <button type="button" class="btn btn-outline-secondary btn-sm" data-bs-dismiss="modal">Cancel</button>
          <form method="post" action="{% url 'project_dataset_delete' entity.pk run_entity.pk model_entity.pk model_run_entity.pk ds_entity.pk %}">
            {% csrf_token %}
            <button type="submit" class="btn btn-danger btn-sm">
              <i class="fa-solid fa-trash me-1"></i>Delete
            </button>
          </form>
        </div>
      </div>
    </div>
  </div>

  <h6 class="fw-semibold text-uppercase text-muted small mb-3">
    <i class="fa-solid fa-circle-info me-1" style="color:#0079C2;"></i>{{ kind_labels_singular.dataset|default:"Dataset" }} Details
  </h6>
  <div class="table-responsive mb-4">
    <table class="table table-striped k-table" style="table-layout:fixed;width:100%;">
      <colgroup><col style="width:18%"><col style="width:82%"></colgroup>
      <tbody>
        <tr><td class="text-muted">Name</td><td>{{ ds_meta.name|default:"—" }}</td></tr>
        <tr><td class="text-muted">Display Name</td><td>{{ ds_meta.display_name|default:"—" }}</td></tr>
        <tr><td class="text-muted">Version</td><td>{{ ds_meta.version|default:"—" }}</td></tr>
        <tr><td class="text-muted">Format</td><td>{{ ds_meta.data_format|default:"—" }}</td></tr>
        <tr><td class="text-muted">Description</td><td>{{ ds_meta.description|default:"—" }}</td></tr>
        {% if ds_meta.registration_author %}
        <tr>
          <td class="text-muted">Author</td>
          <td class="small">
            {{ ds_meta.registration_author.first_name }} {{ ds_meta.registration_author.last_name }}
            {% if ds_meta.registration_author.email %}<span class="text-muted ms-1">&lt;{{ ds_meta.registration_author.email }}&gt;</span>{% endif %}
          </td>
        </tr>
        {% endif %}
        {% if ds_meta.source_code %}
        <tr>
          <td class="text-muted">Source Code</td>
          <td class="small">
            {% if ds_meta.source_code.location %}<div>Location: <a href="{{ ds_meta.source_code.location }}" target="_blank" rel="noopener">{{ ds_meta.source_code.location }}</a></div>{% endif %}
            {% if ds_meta.source_code.branch %}<div>Branch: <code>{{ ds_meta.source_code.branch }}</code></div>{% endif %}
            {% if ds_meta.source_code.tag %}<div>Tag: <code>{{ ds_meta.source_code.tag }}</code></div>{% endif %}
          </td>
        </tr>
        {% endif %}
        {% if ds_meta.location %}
        <tr>
          <td class="text-muted">Location</td>
          <td class="small">
            {% for k, v in ds_meta.location.items %}<div><span class="text-muted">{{ k }}:</span> {{ v }}</div>{% endfor %}
          </td>
        </tr>
        {% endif %}
        {% if ds_meta.temporal_info %}
        <tr>
          <td class="text-muted">Temporal</td>
          <td class="small">
            {% if ds_meta.temporal_info.extent %}<div>Extent: {{ ds_meta.temporal_info.extent }}</div>{% endif %}
            {% if ds_meta.temporal_info.fidelity %}<div>Resolution: {{ ds_meta.temporal_info.fidelity }}</div>{% endif %}
          </td>
        </tr>
        {% endif %}
        {% if ds_meta.spatial_info %}
        <tr>
          <td class="text-muted">Spatial</td>
          <td class="small">
            {% if ds_meta.spatial_info.extent %}<div>Extent: {{ ds_meta.spatial_info.extent }}</div>{% endif %}
            {% if ds_meta.spatial_info.fidelity %}<div>Resolution: {{ ds_meta.spatial_info.fidelity }}</div>{% endif %}
          </td>
        </tr>
        {% endif %}
        {% if ds_meta.scenarios %}
        <tr><td class="text-muted">Scenarios</td><td class="small">{{ ds_meta.scenarios|join:", " }}</td></tr>
        {% endif %}
        {% if ds_meta.weather_years %}
        <tr><td class="text-muted">Weather Years</td><td class="small">{{ ds_meta.weather_years|join:", " }}</td></tr>
        {% endif %}
        {% if ds_meta.model_years %}
        <tr><td class="text-muted">Model Years</td><td class="small">{{ ds_meta.model_years|join:", " }}</td></tr>
        {% endif %}
        {% if ds_meta.units %}
        <tr><td class="text-muted">Units</td><td class="small">{{ ds_meta.units|join:", " }}</td></tr>
        {% endif %}
        {% if ds_meta.comments %}
        <tr><td class="text-muted">Comments</td><td class="small">{{ ds_meta.comments }}</td></tr>
        {% endif %}
      </tbody>
    </table>
  </div>

  <h6 class="fw-semibold text-uppercase text-muted small mb-2">
    <i class="fa-solid fa-sitemap me-1" style="color:#0079C2;"></i>Context
  </h6>
  <div class="table-responsive mb-4">
    <table class="table table-sm k-table" style="table-layout:fixed;width:100%;">
      <colgroup><col style="width:20%"><col style="width:80%"></colgroup>
      <tbody>
        <tr>
          <td class="text-muted">{{ kind_labels_singular.project_run|default:"Project Run" }}</td>
          <td><a href="{% url 'project_run_detail' entity.pk run_entity.pk %}">{{ run_entity.current_version.metadata.name|default:run_entity.name }}</a></td>
        </tr>
        <tr>
          <td class="text-muted">{{ kind_labels_singular.model|default:"Model" }}</td>
          <td><a href="{% url 'project_model_detail' entity.pk model_entity.pk %}">{{ model_entity.current_version.metadata.name|default:model_entity.name }}</a></td>
        </tr>
        <tr>
          <td class="text-muted">{{ kind_labels_singular.model_run|default:"Model Run" }}</td>
          <td><a href="{% url 'project_model_run_detail' entity.pk model_entity.pk model_run_entity.pk %}">{{ model_run_entity.current_version.metadata.name|default:model_run_entity.name }}</a></td>
        </tr>
      </tbody>
    </table>
  </div>

</div>
{% endblock %}
```

- [ ] **Step 3: Run full family tests**

```bash
docker compose exec app python manage.py test pipes.family --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 4: Commit**

```bash
git add pipes/family/templates/project-dataset-list.html \
        pipes/family/templates/project-dataset-detail.html
git commit -m "feat: full dataset list/detail templates"
```

---

## Self-Review

**Spec coverage:**
- ✅ `ProjectDatasetListView` — Task 1 (all datasets via `downstream`, ancestry bulk fetch)
- ✅ `ProjectDatasetDetailView` — Task 1 (full ancestry URL kwargs)
- ✅ `ProjectDatasetDeleteView` — Task 1 (cascades via `downstream(dataset)`, redirects to list)
- ✅ URL names and patterns — Task 1
- ✅ RBAC: Viewer for list/detail, Admin for delete — Task 1
- ✅ Sidebar Datasets link wired to `project_dataset_list` — Task 1
- ✅ `project-dataset-list.html` — Task 2 (Kind/Name/Version/Format/ProjectRun/Model/ModelRun/Created columns)
- ✅ `project-dataset-detail.html` — Task 2 (all DatasetSchemaV1 fields + context table + delete modal)
- ✅ All labels use `kind_labels`/`kind_labels_singular` — both tasks
- ✅ Sidebar active states include `project_dataset_detail` — Task 1

**Placeholder scan:** All code blocks complete. No TBDs.

**Type consistency:** `datasets` list dicts use `entity`, `name`, `version`, `data_format`, `project_run`, `model`, `model_run` — consistent between view and list template. Detail context keys `run_entity`, `model_entity`, `model_run_entity`, `ds_entity`, `ds_meta` — consistent between view and detail template's `{% url %}` calls and field access.
