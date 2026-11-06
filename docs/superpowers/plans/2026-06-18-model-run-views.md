# Model Run Views Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add model run list, detail, and delete views scoped under `project/<project_pk>/models/<model_pk>/runs/`, mirroring the existing model list/detail/delete pattern.

**Architecture:** Three new views (`ProjectModelRunListView`, `ProjectModelRunDetailView`, `ProjectModelRunDeleteView`) follow the exact same structure as `ProjectModelListView`, `ProjectModelDetailView`, `ProjectModelDeleteView`. Two new templates. Three new URL patterns. One modification to `project-model-detail.html` to add a link to the run list.

**Tech Stack:** Django class-based views, Django templates, Bootstrap 5, `downstream()` CTE utility.

## Global Constraints

- Run tests with: `docker compose exec app python manage.py test <path> --settings pipes.settings.local`
- Do not use `.venv` or pyenv — tests run in Docker
- URL names: `project_model_run_list`, `project_model_run_detail`, `project_model_run_delete`
- URL patterns: `/project/<int:project_pk>/models/<int:model_pk>/runs/`, `/runs/<int:run_pk>/`, `/runs/<int:run_pk>/delete/`
- RBAC: Viewer (min_level=1) for list/detail, Admin (min_level=4) for delete — checked on **project** entity
- `model_run` entities are scoped via `downstream(model).filter(kind='model_run')`
- All templates use `kind_labels` and `kind_labels_singular` from context processor
- Template files go in `pipes/family/templates/` (flat, no subdirectory)

---

### Task 1: Three views + URL registration + __init__ export

**Files:**
- Create: `pipes/family/views/ProjectModelRunListView.py`
- Create: `pipes/family/views/ProjectModelRunDetailView.py`
- Create: `pipes/family/views/ProjectModelRunDeleteView.py`
- Modify: `pipes/family/views/__init__.py`
- Modify: `pipes/family/urls.py`
- Test: `pipes/family/tests/test_project_model_run_views.py`

**Interfaces:**
- Produces: URL names `project_model_run_list`, `project_model_run_detail`, `project_model_run_delete`
- Produces: `ProjectModelRunListView` passes `{'entity': project, 'model_entity': model, 'model_runs': [...], 'list_url': ..., 'family': ..., 'kind': ...}` to template
- Produces: `ProjectModelRunDetailView` passes `{'entity': project, 'model_entity': model, 'run_entity': run, 'run_meta': run.current_version.metadata, 'list_url': ..., 'family': ..., 'kind': ...}`
- Produces: `ProjectModelRunDeleteView` redirects to `project_model_run_list(project_pk, model_pk)`

- [ ] **Step 1: Write failing tests**

Create `pipes/family/tests/test_project_model_run_views.py`:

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


class ProjectModelRunListViewTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u1', password='pass')
        self.client.force_login(self.user)
        role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        self.project = make_entity('default', 'project', 'proj1', self.user,
            metadata={'name': 'proj1', 'title': 'P', 'scheduled_start': '2025-01-01',
                      'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}})
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(user=self.user, content_type=ct,
            object_id=self.project.pk, role=role)
        self.run_entity = make_entity('default', 'project_run', 'run1', self.user,
            metadata={'name': 'run1', 'description': 'r', 'scheduled_start': '2025-03-01',
                      'scheduled_end': '2025-09-30'})
        self.model = make_entity('default', 'model', 'dsgrid', self.user,
            metadata={'name': 'dsgrid', 'type': 'Demand', 'description': 'd',
                      'modeling_team': 't', 'scheduled_start': '2025-03-01',
                      'scheduled_end': '2025-04-30'})
        EntityRelationship.objects.create(source=self.project, target=self.run_entity,
            label='runs', created_by=self.user)
        EntityRelationship.objects.create(source=self.run_entity, target=self.model,
            label='requires', created_by=self.user)
        self.model_run = make_entity('default', 'model_run', 'mr1', self.user,
            metadata={'name': 'mr1', 'description': 'run1', 'version': '1.0'})
        EntityRelationship.objects.create(source=self.model, target=self.model_run,
            label='has_run', created_by=self.user)
        self.url = reverse('project_model_run_list',
            kwargs={'project_pk': self.project.pk, 'model_pk': self.model.pk})

    def test_get_200(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_unauthenticated_redirects(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_shows_model_run(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'mr1')

    def test_detail_get_200(self):
        url = reverse('project_model_run_detail',
            kwargs={'project_pk': self.project.pk, 'model_pk': self.model.pk,
                    'run_pk': self.model_run.pk})
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_delete_removes_entity(self):
        url = reverse('project_model_run_delete',
            kwargs={'project_pk': self.project.pk, 'model_pk': self.model.pk,
                    'run_pk': self.model_run.pk})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Entity.objects.filter(pk=self.model_run.pk).exists())
```

- [ ] **Step 2: Run to verify failure**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_model_run_views --settings pipes.settings.local
```

Expected: `NoReverseMatch: Reverse for 'project_model_run_list' not found`

- [ ] **Step 3: Create ProjectModelRunListView**

Create `pipes/family/views/ProjectModelRunListView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity, EntityVersion
from pipes.domain.utils import downstream


class ProjectModelRunListView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied

        model = get_object_or_404(
            downstream(project).filter(kind='model'),
            pk=kwargs['model_pk'],
        )

        run_entities = list(
            downstream(model)
            .filter(kind='model_run')
            .prefetch_related(
                Prefetch('versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions')
            )
        )

        model_runs = []
        for r in run_entities:
            meta = r.current_versions[0].metadata if r.current_versions else {}
            model_runs.append({
                'entity': r,
                'name': meta.get('name', r.name),
                'version': meta.get('version', ''),
                'description': meta.get('description', ''),
                'notes': meta.get('notes', ''),
            })
        model_runs.sort(key=lambda x: x['name'])

        return render(request, 'project-model-run-list.html', {
            'entity': project,
            'model_entity': model,
            'model_runs': model_runs,
            'list_url': reverse('project_list'),
            'family': project.family,
            'kind': project.kind,
        })
```

- [ ] **Step 4: Create ProjectModelRunDetailView**

Create `pipes/family/views/ProjectModelRunDetailView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity
from pipes.domain.utils import downstream


class ProjectModelRunDetailView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied

        model = get_object_or_404(
            downstream(project).filter(kind='model'),
            pk=kwargs['model_pk'],
        )

        run = get_object_or_404(
            downstream(model).filter(kind='model_run'),
            pk=kwargs['run_pk'],
        )

        run_meta = run.current_version.metadata if run.current_version else {}

        return render(request, 'project-model-run-detail.html', {
            'entity': project,
            'model_entity': model,
            'run_entity': run,
            'run_meta': run_meta,
            'list_url': reverse('project_list'),
            'family': project.family,
            'kind': project.kind,
        })
```

- [ ] **Step 5: Create ProjectModelRunDeleteView**

Create `pipes/family/views/ProjectModelRunDeleteView.py`:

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


class ProjectModelRunDeleteView(LoginRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=4):
            raise PermissionDenied

        model = get_object_or_404(
            downstream(project).filter(kind='model'),
            pk=kwargs['model_pk'],
        )

        run = get_object_or_404(
            downstream(model).filter(kind='model_run'),
            pk=kwargs['run_pk'],
        )

        name = run.current_version.metadata.get('name', run.name) if run.current_version else run.name

        with transaction.atomic():
            descendants = downstream(run)
            all_ids = list(descendants.values_list('pk', flat=True)) + [run.pk]
            EntityRelationship.objects.filter(
                Q(source_id__in=all_ids) | Q(target_id__in=all_ids)
            ).delete()
            Entity.objects.filter(pk__in=all_ids).delete()

        messages.success(request, f'"{name}" deleted.')
        return redirect(reverse('project_model_run_list',
            kwargs={'project_pk': project.pk, 'model_pk': model.pk}))
```

- [ ] **Step 6: Export from __init__**

In `pipes/family/views/__init__.py`, add:

```python
from .ProjectModelRunListView import ProjectModelRunListView
from .ProjectModelRunDetailView import ProjectModelRunDetailView
from .ProjectModelRunDeleteView import ProjectModelRunDeleteView
```

- [ ] **Step 7: Register URLs**

In `pipes/family/urls.py`, add import and three paths:

```python
from pipes.family.views import (
    ...
    ProjectModelRunListView,
    ProjectModelRunDetailView,
    ProjectModelRunDeleteView,
)
```

Add after the existing model paths:

```python
    path("project/<int:project_pk>/models/<int:model_pk>/runs/",
         ProjectModelRunListView.as_view(), name="project_model_run_list"),
    path("project/<int:project_pk>/models/<int:model_pk>/runs/<int:run_pk>/",
         ProjectModelRunDetailView.as_view(), name="project_model_run_detail"),
    path("project/<int:project_pk>/models/<int:model_pk>/runs/<int:run_pk>/delete/",
         ProjectModelRunDeleteView.as_view(), name="project_model_run_delete"),
```

- [ ] **Step 8: Create stub templates**

Create `pipes/family/templates/project-model-run-list.html` (minimal stub — full template in Task 2):

```html
{% extends "base.html" %}
{% block content %}
<div class="container-fluid px-4 my-4">
  <h4>{{ kind_labels.model_run|default:"Model Runs" }}</h4>
  {% for mr in model_runs %}
    <p>{{ mr.name }}</p>
  {% endfor %}
</div>
{% endblock %}
```

Create `pipes/family/templates/project-model-run-detail.html` (minimal stub):

```html
{% extends "base.html" %}
{% block content %}
<div class="container-fluid px-4 my-4">
  <h4>{{ run_meta.name|default:run_entity.name }}</h4>
</div>
{% endblock %}
```

- [ ] **Step 9: Run tests**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_model_run_views --settings pipes.settings.local
```

Expected: all 5 tests pass.

- [ ] **Step 10: Commit**

```bash
git add pipes/family/views/ProjectModelRunListView.py \
        pipes/family/views/ProjectModelRunDetailView.py \
        pipes/family/views/ProjectModelRunDeleteView.py \
        pipes/family/views/__init__.py \
        pipes/family/urls.py \
        pipes/family/templates/project-model-run-list.html \
        pipes/family/templates/project-model-run-detail.html \
        pipes/family/tests/test_project_model_run_views.py
git commit -m "feat: add ProjectModelRunListView, DetailView, DeleteView with URL patterns"
```

---

### Task 2: Full templates + model detail link

**Files:**
- Modify: `pipes/family/templates/project-model-run-list.html` (replace stub with full template)
- Modify: `pipes/family/templates/project-model-run-detail.html` (replace stub with full template)
- Modify: `pipes/family/templates/project-model-detail.html` (add link to run list)

**Interfaces:**
- Consumes: `project_model_run_list`, `project_model_run_detail`, `project_model_run_delete` URL names from Task 1
- Consumes context for list: `entity` (project), `model_entity` (model), `model_runs` (list of dicts)
- Consumes context for detail: `entity`, `model_entity`, `run_entity`, `run_meta` (metadata dict)

- [ ] **Step 1: Write full project-model-run-list.html**

Replace the stub at `pipes/family/templates/project-model-run-list.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}{{ kind_labels.model_run|default:"Model Runs" }} — PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/family.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
      <li class="breadcrumb-item"><a href="{{ list_url }}">{{ kind_labels.project|default:"Projects" }}</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_overview' entity.pk %}">{{ kind_labels_singular.project|default:"Project" }}[{{ entity.pk }}]</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_model_list' entity.pk %}">{{ kind_labels.model|default:"Models" }}</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_model_detail' entity.pk model_entity.pk %}">{{ kind_labels_singular.model|default:"Model" }}[{{ model_entity.pk }}]</a></li>
      <li class="breadcrumb-item active" aria-current="page">{{ kind_labels.model_run|default:"Model Runs" }}</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "project-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  <div class="mb-4">
    <h4 class="mb-1 fw-semibold">{{ kind_labels.model_run|default:"Model Runs" }}</h4>
    <p class="text-muted small mb-0">
      {{ kind_labels.model_run|default:"Model Runs" }} for
      {{ kind_labels_singular.model|default:"Model" }}({{ model_entity.current_version.metadata.name|default:model_entity.name }})
    </p>
  </div>

  {% if model_runs %}
  <div class="table-responsive">
    <table class="table k-table" style="table-layout:fixed;width:100%;">
      <colgroup>
        <col style="width:22%">
        <col style="width:14%">
        <col style="width:46%">
        <col style="width:18%">
      </colgroup>
      <thead>
        <tr>
          <th scope="col">Name</th>
          <th scope="col">Version</th>
          <th scope="col">Description</th>
          <th scope="col">Notes</th>
        </tr>
      </thead>
      <tbody>
        {% for mr in model_runs %}
        <tr>
          <td class="fw-medium text-truncate">
            <a href="{% url 'project_model_run_detail' entity.pk model_entity.pk mr.entity.pk %}">{{ mr.name }}</a>
          </td>
          <td class="text-muted">{{ mr.version|default:"—" }}</td>
          <td class="text-muted text-truncate">{{ mr.description|default:"—" }}</td>
          <td class="text-muted text-truncate">{{ mr.notes|default:"—" }}</td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
  {% else %}
  <p class="text-muted small">No {{ kind_labels.model_run|default:"model runs" }} yet.</p>
  {% endif %}

</div>
{% endblock %}
```

- [ ] **Step 2: Write full project-model-run-detail.html**

Replace the stub at `pipes/family/templates/project-model-run-detail.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}{{ run_meta.name|default:run_entity.name }} — PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/family.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
      <li class="breadcrumb-item"><a href="{{ list_url }}">{{ kind_labels.project|default:"Projects" }}</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_overview' entity.pk %}">{{ kind_labels_singular.project|default:"Project" }}[{{ entity.pk }}]</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_model_list' entity.pk %}">{{ kind_labels.model|default:"Models" }}</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_model_detail' entity.pk model_entity.pk %}">{{ kind_labels_singular.model|default:"Model" }}[{{ model_entity.pk }}]</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_model_run_list' entity.pk model_entity.pk %}">{{ kind_labels.model_run|default:"Model Runs" }}</a></li>
      <li class="breadcrumb-item active" aria-current="page">{{ kind_labels_singular.model_run|default:"Model Run" }}[{{ run_entity.pk }}]</li>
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
      <h4 class="mb-1 fw-semibold">{{ kind_labels_singular.model_run|default:"Model Run" }}: {{ run_meta.name|default:run_entity.name }}</h4>
      {% if run_meta.description %}
        <p class="text-muted small mb-0">{{ run_meta.description }}</p>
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
             data-bs-toggle="modal" data-bs-target="#deleteRunModal">
            <i class="fa-solid fa-trash me-2 fa-sm"></i>Delete {{ kind_labels_singular.model_run|default:"Model Run" }}
          </a>
        </li>
      </ul>
    </div>
  </div>

  <div class="modal fade" id="deleteRunModal" tabindex="-1" aria-hidden="true">
    <div class="modal-dialog modal-dialog-centered">
      <div class="modal-content">
        <div class="modal-header">
          <h6 class="modal-title">
            <i class="fa-solid fa-triangle-exclamation me-2 text-danger"></i>Delete {{ kind_labels_singular.model_run|default:"Model Run" }}
          </h6>
          <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
        </div>
        <div class="modal-body small">
          Are you sure you want to delete <strong>{{ run_meta.name|default:run_entity.name }}</strong>? This action cannot be undone.
        </div>
        <div class="modal-footer">
          <button type="button" class="btn btn-outline-secondary btn-sm" data-bs-dismiss="modal">Cancel</button>
          <form method="post" action="{% url 'project_model_run_delete' entity.pk model_entity.pk run_entity.pk %}">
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
    <i class="fa-solid fa-circle-info me-1" style="color:#0079C2;"></i>{{ kind_labels_singular.model_run|default:"Model Run" }} Details
  </h6>
  <div class="table-responsive mb-4">
    <table class="table table-striped k-table" style="table-layout:fixed;width:100%;">
      <colgroup>
        <col style="width:18%">
        <col style="width:82%">
      </colgroup>
      <tbody>
        <tr><td class="text-muted">Name</td><td>{{ run_meta.name|default:"—" }}</td></tr>
        <tr><td class="text-muted">Version</td><td>{{ run_meta.version|default:"—" }}</td></tr>
        <tr><td class="text-muted">Description</td><td>{{ run_meta.description|default:"—" }}</td></tr>
        <tr><td class="text-muted">Notes</td><td>{{ run_meta.notes|default:"—" }}</td></tr>
        {% if run_meta.assumptions %}
        <tr>
          <td class="text-muted">Assumptions</td>
          <td>
            <ul class="mb-0 ps-3 small">
              {% for a in run_meta.assumptions %}<li>{{ a }}</li>{% endfor %}
            </ul>
          </td>
        </tr>
        {% endif %}
        {% if run_meta.source_code %}
        <tr>
          <td class="text-muted">Source Code</td>
          <td class="small">
            {% if run_meta.source_code.repo %}<div>Repo: <a href="{{ run_meta.source_code.repo }}" target="_blank" rel="noopener">{{ run_meta.source_code.repo }}</a></div>{% endif %}
            {% if run_meta.source_code.branch %}<div>Branch: <code>{{ run_meta.source_code.branch }}</code></div>{% endif %}
            {% if run_meta.source_code.commit %}<div>Commit: <code>{{ run_meta.source_code.commit }}</code></div>{% endif %}
          </td>
        </tr>
        {% endif %}
        {% if run_meta.config %}
        <tr>
          <td class="text-muted">Config</td>
          <td class="small">
            {% for k, v in run_meta.config.items %}<div><span class="text-muted">{{ k }}:</span> {{ v }}</div>{% endfor %}
          </td>
        </tr>
        {% endif %}
        {% if run_meta.env_deps %}
        <tr>
          <td class="text-muted">Env Deps</td>
          <td class="small">
            {% for k, v in run_meta.env_deps.items %}<div><span class="text-muted">{{ k }}:</span> {{ v }}</div>{% endfor %}
          </td>
        </tr>
        {% endif %}
      </tbody>
    </table>
  </div>

</div>
{% endblock %}
```

- [ ] **Step 3: Add Model Runs link to project-model-detail.html**

In `pipes/family/templates/project-model-detail.html`, find the end of the model details k-table (just before `{% endblock %}`). Add a Model Runs section after the last table:

```html
  <h6 class="fw-semibold text-uppercase text-muted small mb-3 mt-5">
    <i class="fa-solid fa-rotate me-1" style="color:#0079C2;"></i>{{ kind_labels.model_run|default:"Model Runs" }}
  </h6>
  <a href="{% url 'project_model_run_list' entity.pk model_entity.pk %}" class="btn btn-sm btn-outline-secondary">
    <i class="fa-solid fa-arrow-up-right-from-square me-1 fa-sm"></i>View {{ kind_labels.model_run|default:"Model Runs" }}
  </a>
```

- [ ] **Step 4: Run full family tests**

```bash
docker compose exec app python manage.py test pipes.family --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/family/templates/project-model-run-list.html \
        pipes/family/templates/project-model-run-detail.html \
        pipes/family/templates/project-model-detail.html
git commit -m "feat: full model run list/detail templates and model detail link"
```

---

## Self-Review

**Spec coverage:**
- ✅ `ProjectModelRunListView` — Task 1
- ✅ `ProjectModelRunDetailView` — Task 1
- ✅ `ProjectModelRunDeleteView` — Task 1
- ✅ URL names `project_model_run_list/detail/delete` — Task 1
- ✅ RBAC: Viewer for list/detail, Admin for delete — Task 1
- ✅ `downstream(model).filter(kind='model_run')` scoping — Task 1
- ✅ `project-model-run-list.html` full template — Task 2
- ✅ `project-model-run-detail.html` with all `ModelRunSchemaV1` fields + delete modal — Task 2
- ✅ Link from model detail to run list — Task 2
- ✅ All labels use `kind_labels` / `kind_labels_singular` — both tasks
- ✅ Left sidebar unchanged — out of scope confirmed

**Placeholder scan:** All code blocks complete. No TBDs.

**Type consistency:** `model_runs` list dicts use `entity`, `name`, `version`, `description`, `notes` — consistent between view and list template. `run_meta` is a raw metadata dict — accessed via `.name`, `.version`, etc. in detail template consistently.
