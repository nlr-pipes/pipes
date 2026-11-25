# Task Views Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add project-scoped task list, task detail, and task delete views, plus an inline tasks table on the dataset detail page.

**Architecture:** Tasks are leaf-node entities (kind=`task`) linked to datasets via `EntityRelationship(source=dataset, target=task, label='requires')`. Three new CBVs mirror the existing `ProjectDataset*` views; two new templates mirror `project-dataset-list.html` and `project-dataset-detail.html`. The dataset detail template gains an inline tasks section matching the inline datasets section on model run detail.

**Tech Stack:** Django 4.x CBVs, PostgreSQL recursive CTEs (`downstream()`), Django templates, Bootstrap 5, Font Awesome 6.

## Global Constraints

- Run all tests with: `docker compose exec app python manage.py test <test-path> --settings pipes.settings.local`
- Never use `.venv` or `pyenv` — use the Docker container only.
- All new view files go in `pipes/family/views/` as individual files (one class per file).
- All templates go in `pipes/family/templates/`.
- Access level constants: Viewer=1, Contributor=2, Editor=3, Admin=4.
- URL names: `project_task_list`, `project_task_detail`, `project_task_delete`.
- Template context variable naming: `entity` = project, `ds_entity` = dataset, `task_entity` = task, `task_meta` = task metadata dict, `can_delete` = bool (Editor+).
- Status badge colors: `SUCCESS`→green (`#7DA544`), `RUNNING`→blue (`#0079C2`), `PENDING`→yellow (`#FFC423`, dark text), `FAILURE`→red (`btn-outline-danger` style, `#dc3545`).

---

## File Map

| Action | Path |
|--------|------|
| Create | `pipes/family/views/ProjectTaskListView.py` |
| Create | `pipes/family/views/ProjectTaskDetailView.py` |
| Create | `pipes/family/views/ProjectTaskDeleteView.py` |
| Create | `pipes/family/templates/project-task-list.html` |
| Create | `pipes/family/templates/project-task-detail.html` |
| Create | `pipes/family/tests/test_project_task_views.py` |
| Modify | `pipes/family/views/__init__.py` |
| Modify | `pipes/family/urls.py` |
| Modify | `pipes/family/templates/project-left-sidebar.html` |
| Modify | `pipes/family/templates/project-dataset-detail.html` |

---

## Task 1: ProjectTaskListView + template + tests

**Files:**
- Create: `pipes/family/views/ProjectTaskListView.py`
- Create: `pipes/family/templates/project-task-list.html`
- Create: `pipes/family/tests/test_project_task_views.py`
- Modify: `pipes/family/views/__init__.py` (add one import)
- Modify: `pipes/family/urls.py` (add one URL pattern + import)

**Interfaces:**
- Produces: `ProjectTaskListView` class importable from `pipes.family.views`; URL name `project_task_list` resolving to `project/<int:pk>/tasks/`; template `project-task-list.html` receiving context `{entity, tasks, list_url, family, kind}` where `tasks` is a list of dicts `{entity, name, label, status, dataset, model_run, model, project_run}`.

- [ ] **Step 1: Write the failing tests**

Create `pipes/family/tests/test_project_task_views.py`:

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


class ProjectTaskViewsTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u1', password='pass')
        self.client.force_login(self.user)
        admin_role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        editor_role, _ = AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3})
        viewer_role, _ = AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})

        self.project = make_entity('default', 'project', 'proj1', self.user,
            metadata={'name': 'proj1', 'title': 'P', 'scheduled_start': '2025-01-01',
                      'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}})
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct,
            object_id=self.project.pk, role=admin_role,
        )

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
        self.task = make_entity('default', 'task', 'task1', self.user,
            metadata={
                'name': 'task1',
                'label': 'QAQC',
                'description': 'A test task',
                'status': 'PENDING',
                'steps': [],
                'input_datasets': [],
                'output_datasets': [],
                'input_parameters': {},
                'output_values': {},
                'logs': '',
                'notes': '',
            })

        EntityRelationship.objects.create(
            source=self.project, target=self.project_run, label='runs', created_by=self.user)
        EntityRelationship.objects.create(
            source=self.project_run, target=self.model, label='requires', created_by=self.user)
        EntityRelationship.objects.create(
            source=self.model, target=self.model_run, label='performs', created_by=self.user)
        EntityRelationship.objects.create(
            source=self.model_run, target=self.dataset, label='produced', created_by=self.user)
        EntityRelationship.objects.create(
            source=self.dataset, target=self.task, label='requires', created_by=self.user)

        # Second user with no access
        self.other_user = User.objects.create_user(username='u2', password='pass')
        # Editor user for delete tests
        self.editor_user = User.objects.create_user(username='u3', password='pass')
        UserResourceBinding.objects.create(
            user=self.editor_user, content_type=ct,
            object_id=self.project.pk, role=editor_role,
        )
        # Viewer user
        self.viewer_user = User.objects.create_user(username='u4', password='pass')
        UserResourceBinding.objects.create(
            user=self.viewer_user, content_type=ct,
            object_id=self.project.pk, role=viewer_role,
        )

    # --- List view ---

    def test_list_get_200(self):
        url = reverse('project_task_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_list_shows_task(self):
        url = reverse('project_task_list', kwargs={'pk': self.project.pk})
        self.assertContains(self.client.get(url), 'task1')

    def test_list_unauthenticated_redirects(self):
        self.client.logout()
        url = reverse('project_task_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_list_no_permission_raises_403(self):
        self.client.force_login(self.other_user)
        url = reverse('project_task_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 403)
```

- [ ] **Step 2: Run failing tests**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_task_views --settings pipes.settings.local
```

Expected: `ERROR` — `ProjectTaskListView` not found / URL not registered.

- [ ] **Step 3: Implement ProjectTaskListView**

Create `pipes/family/views/ProjectTaskListView.py`:

```python
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.domain.utils import downstream


class ProjectTaskListView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        active_family = request.session.get('active_family', 'default')
        try:
            project = Entity.objects.get(pk=kwargs['pk'], family=active_family, kind='project')
        except Entity.DoesNotExist:
            messages.info(request, 'The page you were viewing belongs to a different family. Showing projects for the current family.')
            return redirect(reverse('project_list'))
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied

        task_entities = list(
            downstream(project)
            .filter(kind='task')
            .prefetch_related(
                Prefetch('versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions')
            )
        )

        task_ids = [t.pk for t in task_entities]

        # requires: dataset → task (dataset is source, task is target)
        dataset_by_task = {}
        for rel in EntityRelationship.objects.filter(
            target_id__in=task_ids, label='requires'
        ).select_related('source'):
            dataset_by_task[rel.target_id] = rel.source

        dataset_ids = [e.pk for e in dataset_by_task.values()]

        # produced: model_run → dataset
        model_run_by_dataset = {}
        for rel in EntityRelationship.objects.filter(
            target_id__in=dataset_ids, label='produced'
        ).select_related('source'):
            model_run_by_dataset[rel.target_id] = rel.source

        model_run_ids = [e.pk for e in model_run_by_dataset.values()]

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

        tasks = []
        for t in task_entities:
            meta = t.current_versions[0].metadata if t.current_versions else {}
            dataset = dataset_by_task.get(t.pk)
            model_run = model_run_by_dataset.get(dataset.pk) if dataset else None
            model = model_by_run.get(model_run.pk) if model_run else None
            project_run = project_run_by_model.get(model.pk) if model else None
            tasks.append({
                'entity': t,
                'name': meta.get('name', t.name),
                'label': meta.get('label', ''),
                'status': meta.get('status', ''),
                'dataset': dataset,
                'model_run': model_run,
                'model': model,
                'project_run': project_run,
            })
        tasks.sort(key=lambda x: x['name'])

        return render(request, 'project-task-list.html', {
            'entity': project,
            'tasks': tasks,
            'list_url': reverse('project_list'),
            'family': project.family,
            'kind': project.kind,
        })
```

- [ ] **Step 4: Add import to views/__init__.py**

Open `pipes/family/views/__init__.py` and add at the end:

```python
from .ProjectTaskListView import ProjectTaskListView
```

- [ ] **Step 5: Register URL in urls.py**

In `pipes/family/urls.py`, add the import:

```python
from pipes.family.views import (
    ...
    ProjectTaskListView,
)
```

And add the URL pattern (after the dataset patterns):

```python
path("project/<int:pk>/tasks/",
     ProjectTaskListView.as_view(), name="project_task_list"),
```

- [ ] **Step 6: Create project-task-list.html**

Create `pipes/family/templates/project-task-list.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}{{ kind_labels.task|default:"Tasks" }} — PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/family.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
      <li class="breadcrumb-item"><a href="{{ list_url }}">{{ kind_labels.project|default:"Projects" }}</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_overview' entity.pk %}">{{ kind_labels_singular.project|default:"Project" }}[{{ entity.pk }}]</a></li>
      <li class="breadcrumb-item active" aria-current="page">{{ kind_labels.task|default:"Tasks" }}</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "project-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  <div class="mb-4">
    <h4 class="mb-1 fw-semibold">{{ kind_labels.task|default:"Tasks" }}</h4>
    <p class="text-muted small mb-0">All {{ kind_labels.task|default:"tasks" }} under {{ kind_labels_singular.project|default:"Project" }}({{ entity.current_version.metadata.name|default:entity.name }})</p>
  </div>

  {% if tasks %}
  <div class="table-responsive">
    <table class="table k-table" style="table-layout:fixed;width:100%;">
      <colgroup>
        <col style="width:7%">
        <col style="width:14%">
        <col style="width:8%">
        <col style="width:9%">
        <col style="width:13%">
        <col style="width:13%">
        <col style="width:13%">
        <col style="width:13%">
        <col style="width:10%">
      </colgroup>
      <thead>
        <tr>
          <th scope="col">Kind</th>
          <th scope="col">Name</th>
          <th scope="col">Label</th>
          <th scope="col">Status</th>
          <th scope="col">{{ kind_labels_singular.dataset|default:"Dataset" }}</th>
          <th scope="col">{{ kind_labels_singular.model_run|default:"Model Run" }}</th>
          <th scope="col">{{ kind_labels_singular.model|default:"Model" }}</th>
          <th scope="col">{{ kind_labels_singular.project_run|default:"Project Run" }}</th>
          <th scope="col">Created</th>
        </tr>
      </thead>
      <tbody>
        {% for t in tasks %}
        <tr>
          <td class="text-muted small">{{ kind_labels_singular.task|default:"Task" }}</td>
          <td class="fw-medium text-truncate">
            <a href="{% url 'project_task_detail' entity.pk t.entity.pk %}">{{ t.name }}</a>
          </td>
          <td class="text-muted small">{{ t.label|default:"—" }}</td>
          <td class="small">
            {% if t.status == "SUCCESS" %}
              <span class="badge" style="background-color:#7DA544;">SUCCESS</span>
            {% elif t.status == "RUNNING" %}
              <span class="badge" style="background-color:#0079C2;">RUNNING</span>
            {% elif t.status == "PENDING" %}
              <span class="badge" style="background-color:#FFC423;color:#333;">PENDING</span>
            {% elif t.status == "FAILURE" %}
              <span class="badge" style="background-color:#dc3545;">FAILURE</span>
            {% else %}
              <span class="text-muted">—</span>
            {% endif %}
          </td>
          <td class="text-truncate">
            {% if t.dataset and t.project_run and t.model and t.model_run %}
              <a href="{% url 'project_dataset_detail' entity.pk t.project_run.pk t.model.pk t.model_run.pk t.dataset.pk %}">{{ t.dataset.name }}</a>
            {% elif t.dataset %}
              {{ t.dataset.name }}
            {% else %}
              <span class="text-muted">—</span>
            {% endif %}
          </td>
          <td class="text-truncate">
            {% if t.model_run and t.model and t.project_run %}
              <a href="{% url 'project_model_run_detail' entity.pk t.model.pk t.model_run.pk %}">{{ t.model_run.name }}</a>
            {% else %}
              <span class="text-muted">—</span>
            {% endif %}
          </td>
          <td class="text-truncate">
            {% if t.model %}
              <a href="{% url 'project_model_detail' entity.pk t.model.pk %}">{{ t.model.name }}</a>
            {% else %}
              <span class="text-muted">—</span>
            {% endif %}
          </td>
          <td class="text-truncate">
            {% if t.project_run %}
              <a href="{% url 'project_run_detail' entity.pk t.project_run.pk %}">{{ t.project_run.name }}</a>
            {% else %}
              <span class="text-muted">—</span>
            {% endif %}
          </td>
          <td class="text-muted small">{{ t.entity.created_at|date:"Y-m-d" }}</td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
  {% else %}
  <p class="text-muted small">No {{ kind_labels.task|default:"tasks" }} yet.</p>
  {% endif %}

</div>
{% endblock %}
```

- [ ] **Step 7: Run the list tests — expect PASS**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_list_get_200 pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_list_shows_task pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_list_unauthenticated_redirects pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_list_no_permission_raises_403 --settings pipes.settings.local
```

Expected: 4 tests pass.

- [ ] **Step 8: Commit**

```bash
git add pipes/family/views/ProjectTaskListView.py \
        pipes/family/views/__init__.py \
        pipes/family/urls.py \
        pipes/family/templates/project-task-list.html \
        pipes/family/tests/test_project_task_views.py
git commit -m "feat: add ProjectTaskListView and project-task-list template"
```

---

## Task 2: ProjectTaskDetailView + template + tests

**Files:**
- Create: `pipes/family/views/ProjectTaskDetailView.py`
- Create: `pipes/family/templates/project-task-detail.html`
- Modify: `pipes/family/views/__init__.py` (add one import)
- Modify: `pipes/family/urls.py` (add one URL pattern + import)
- Modify: `pipes/family/tests/test_project_task_views.py` (add detail tests)

**Interfaces:**
- Consumes: `ProjectTaskViewsTest.setUp` fixture from Task 1 (same file, same class).
- Produces: `ProjectTaskDetailView` class; URL name `project_task_detail` at `project/<int:project_pk>/tasks/<int:task_pk>/`; template `project-task-detail.html` receiving context `{entity, task_entity, task_meta, ds_entity, model_run_entity, model_entity, run_entity, list_url, family, kind, can_delete}`.

- [ ] **Step 1: Add detail tests to test_project_task_views.py**

Append to the `ProjectTaskViewsTest` class in `pipes/family/tests/test_project_task_views.py`:

```python
    # --- Detail view ---

    def test_detail_get_200(self):
        url = reverse('project_task_detail', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_detail_shows_task_name(self):
        url = reverse('project_task_detail', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        self.assertContains(self.client.get(url), 'task1')

    def test_detail_shows_label(self):
        url = reverse('project_task_detail', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        self.assertContains(self.client.get(url), 'QAQC')

    def test_detail_no_permission_raises_403(self):
        self.client.force_login(self.other_user)
        url = reverse('project_task_detail', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_detail_task_not_in_project_raises_404(self):
        other_project = make_entity('default', 'project', 'other', self.user,
            metadata={'name': 'other', 'title': 'O', 'scheduled_start': '2025-01-01',
                      'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}})
        ct = ContentType.objects.get_for_model(Entity)
        admin_role = AccessRole.objects.get(name='Admin')
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct,
            object_id=other_project.pk, role=admin_role,
        )
        url = reverse('project_task_detail', kwargs={
            'project_pk': other_project.pk,
            'task_pk': self.task.pk,
        })
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_detail_can_delete_shown_for_editor(self):
        self.client.force_login(self.editor_user)
        url = reverse('project_task_detail', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        self.assertContains(self.client.get(url), 'Delete')

    def test_detail_delete_hidden_for_viewer(self):
        self.client.force_login(self.viewer_user)
        url = reverse('project_task_detail', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'deleteTaskModal')
```

- [ ] **Step 2: Run failing tests**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_detail_get_200 --settings pipes.settings.local
```

Expected: `ERROR` — `project_task_detail` URL not found.

- [ ] **Step 3: Implement ProjectTaskDetailView**

Create `pipes/family/views/ProjectTaskDetailView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity, EntityRelationship
from pipes.domain.utils import downstream


class ProjectTaskDetailView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied

        # IDOR guard: task must be downstream of this project
        task = get_object_or_404(
            downstream(project).filter(kind='task'),
            pk=kwargs['task_pk'],
        )

        task_meta = task.current_version.metadata if task.current_version else {}

        # Walk up ancestry: task → dataset (dataset is source of 'requires' rel targeting task)
        ds_rel = EntityRelationship.objects.filter(
            target=task, label='requires'
        ).select_related('source').first()
        dataset = ds_rel.source if ds_rel else None

        # dataset → model_run (model_run is source of 'produced' rel targeting dataset)
        model_run = None
        if dataset:
            mr_rel = EntityRelationship.objects.filter(
                target=dataset, label='produced'
            ).select_related('source').first()
            model_run = mr_rel.source if mr_rel else None

        # model_run → model (model is source of 'performs' rel targeting model_run)
        model = None
        if model_run:
            m_rel = EntityRelationship.objects.filter(
                target=model_run, label='performs'
            ).select_related('source').first()
            model = m_rel.source if m_rel else None

        # model → project_run (project_run is source of 'requires' rel targeting model)
        project_run = None
        if model:
            pr_rel = EntityRelationship.objects.filter(
                target=model, label='requires'
            ).select_related('source').first()
            project_run = pr_rel.source if pr_rel else None

        can_delete = request.user.is_superuser or user_has_role_on_object(request.user, project, min_level=3)

        return render(request, 'project-task-detail.html', {
            'entity': project,
            'task_entity': task,
            'task_meta': task_meta,
            'ds_entity': dataset,
            'model_run_entity': model_run,
            'model_entity': model,
            'run_entity': project_run,
            'list_url': reverse('project_list'),
            'family': project.family,
            'kind': project.kind,
            'can_delete': can_delete,
        })
```

- [ ] **Step 4: Add import to views/__init__.py**

Append to `pipes/family/views/__init__.py`:

```python
from .ProjectTaskDetailView import ProjectTaskDetailView
```

- [ ] **Step 5: Register URL in urls.py**

Add to the import in `urls.py`:
```python
from pipes.family.views import (
    ...
    ProjectTaskDetailView,
)
```

Add URL pattern after the task list pattern:
```python
path("project/<int:project_pk>/tasks/<int:task_pk>/",
     ProjectTaskDetailView.as_view(), name="project_task_detail"),
```

- [ ] **Step 6: Create project-task-detail.html**

Create `pipes/family/templates/project-task-detail.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}{{ task_meta.name|default:task_entity.name }} — PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/family.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
      <li class="breadcrumb-item"><a href="{{ list_url }}">{{ kind_labels.project|default:"Projects" }}</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_overview' entity.pk %}">{{ kind_labels_singular.project|default:"Project" }}[{{ entity.pk }}]</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_task_list' entity.pk %}">{{ kind_labels.task|default:"Tasks" }}</a></li>
      <li class="breadcrumb-item active" aria-current="page">{{ kind_labels_singular.task|default:"Task" }}[{{ task_entity.pk }}]</li>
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
      <h4 class="mb-1 fw-semibold">{{ kind_labels_singular.task|default:"Task" }}: {{ task_meta.name|default:task_entity.name }}</h4>
      {% if task_meta.description %}
        <p class="text-muted small mb-0">{{ task_meta.description }}</p>
      {% endif %}
    </div>
    {% if can_delete %}
    <div class="d-flex gap-2">
      <div class="dropdown">
        <button class="btn btn-sm btn-outline-secondary dropdown-toggle" type="button"
                data-bs-toggle="dropdown" aria-expanded="false">
          <i class="fa-solid fa-gear me-1 fa-sm" style="color:#0079C2;"></i>Actions
        </button>
        <ul class="dropdown-menu dropdown-menu-end shadow" style="min-width:180px;font-size:0.82rem;">
          <li><h6 class="dropdown-header text-uppercase text-danger" style="font-size:0.65rem;letter-spacing:0.05em;">Danger Zone</h6></li>
          <li>
            <a class="dropdown-item text-danger py-1" href="#"
               data-bs-toggle="modal" data-bs-target="#deleteTaskModal">
              <i class="fa-solid fa-trash me-2 fa-sm"></i>Delete {{ kind_labels_singular.task|default:"Task" }}
            </a>
          </li>
        </ul>
      </div>
      <div class="modal fade" id="deleteTaskModal" tabindex="-1" aria-hidden="true">
        <div class="modal-dialog modal-dialog-centered">
          <div class="modal-content">
            <div class="modal-header">
              <h6 class="modal-title">
                <i class="fa-solid fa-triangle-exclamation me-2 text-danger"></i>Delete {{ kind_labels_singular.task|default:"Task" }}
              </h6>
              <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
            </div>
            <div class="modal-body small">
              Are you sure you want to delete <strong>{{ task_meta.name|default:task_entity.name }}</strong>? This action cannot be undone.
            </div>
            <div class="modal-footer">
              <button type="button" class="btn btn-outline-secondary btn-sm" data-bs-dismiss="modal">Cancel</button>
              <form method="post" action="{% url 'project_task_delete' entity.pk task_entity.pk %}">
                {% csrf_token %}
                <button type="submit" class="btn btn-danger btn-sm">
                  <i class="fa-solid fa-trash me-1"></i>Delete
                </button>
              </form>
            </div>
          </div>
        </div>
      </div>
    </div>
    {% endif %}
  </div>

  <h6 class="fw-semibold text-uppercase text-muted small mb-3">
    <i class="fa-solid fa-circle-info me-1" style="color:#0079C2;"></i>{{ kind_labels_singular.task|default:"Task" }} Details
  </h6>
  <div class="table-responsive mb-4">
    <table class="table table-striped k-table" style="table-layout:fixed;width:100%;">
      <colgroup><col style="width:18%"><col style="width:82%"></colgroup>
      <tbody>
        <tr><td class="text-muted">Name</td><td>{{ task_meta.name|default:"—" }}</td></tr>
        <tr><td class="text-muted">Label</td><td>{{ task_meta.label|default:"—" }}</td></tr>
        <tr>
          <td class="text-muted">Status</td>
          <td>
            {% if task_meta.status == "SUCCESS" %}
              <span class="badge" style="background-color:#7DA544;">SUCCESS</span>
            {% elif task_meta.status == "RUNNING" %}
              <span class="badge" style="background-color:#0079C2;">RUNNING</span>
            {% elif task_meta.status == "PENDING" %}
              <span class="badge" style="background-color:#FFC423;color:#333;">PENDING</span>
            {% elif task_meta.status == "FAILURE" %}
              <span class="badge" style="background-color:#dc3545;">FAILURE</span>
            {% else %}
              <span class="text-muted">—</span>
            {% endif %}
          </td>
        </tr>
        <tr><td class="text-muted">Description</td><td>{{ task_meta.description|default:"—" }}</td></tr>
        {% if task_meta.assignee %}
        <tr>
          <td class="text-muted">Assignee</td>
          <td class="small">
            {{ task_meta.assignee.first_name }} {{ task_meta.assignee.last_name }}
            {% if task_meta.assignee.email %}<span class="text-muted ms-1">&lt;{{ task_meta.assignee.email }}&gt;</span>{% endif %}
            {% if task_meta.assignee.organization %}<span class="text-muted ms-1">— {{ task_meta.assignee.organization }}</span>{% endif %}
          </td>
        </tr>
        {% endif %}
        {% if task_meta.scheduled_start %}
        <tr><td class="text-muted">Scheduled Start</td><td class="small">{{ task_meta.scheduled_start }}</td></tr>
        {% endif %}
        {% if task_meta.scheduled_end %}
        <tr><td class="text-muted">Scheduled End</td><td class="small">{{ task_meta.scheduled_end }}</td></tr>
        {% endif %}
        {% if task_meta.completion_date %}
        <tr><td class="text-muted">Completion Date</td><td class="small">{{ task_meta.completion_date }}</td></tr>
        {% endif %}
        {% if task_meta.source_code %}
        <tr>
          <td class="text-muted">Source Code</td>
          <td class="small">
            {% if task_meta.source_code.location %}<div>Location: <a href="{{ task_meta.source_code.location }}" target="_blank" rel="noopener">{{ task_meta.source_code.location }}</a></div>{% endif %}
            {% if task_meta.source_code.branch %}<div>Branch: <code>{{ task_meta.source_code.branch }}</code></div>{% endif %}
            {% if task_meta.source_code.tag %}<div>Tag: <code>{{ task_meta.source_code.tag }}</code></div>{% endif %}
          </td>
        </tr>
        {% endif %}
        {% if task_meta.input_datasets %}
        <tr><td class="text-muted">Input Datasets</td><td class="small">{{ task_meta.input_datasets|join:", " }}</td></tr>
        {% endif %}
        {% if task_meta.output_datasets %}
        <tr><td class="text-muted">Output Datasets</td><td class="small">{{ task_meta.output_datasets|join:", " }}</td></tr>
        {% endif %}
        {% if task_meta.input_parameters %}
        <tr>
          <td class="text-muted">Input Parameters</td>
          <td class="small">
            {% for k, v in task_meta.input_parameters.items %}<div><span class="text-muted">{{ k }}:</span> {{ v }}</div>{% endfor %}
          </td>
        </tr>
        {% endif %}
        {% if task_meta.output_values %}
        <tr>
          <td class="text-muted">Output Values</td>
          <td class="small">
            {% for k, v in task_meta.output_values.items %}<div><span class="text-muted">{{ k }}:</span> {{ v }}</div>{% endfor %}
          </td>
        </tr>
        {% endif %}
        {% if task_meta.logs %}
        <tr><td class="text-muted">Logs</td><td class="small"><code>{{ task_meta.logs }}</code></td></tr>
        {% endif %}
        {% if task_meta.notes %}
        <tr><td class="text-muted">Notes</td><td class="small">{{ task_meta.notes }}</td></tr>
        {% endif %}
        {% if task_meta.steps %}
        <tr>
          <td class="text-muted">Steps</td>
          <td class="small">
            <ol class="mb-0 ps-3">
              {% for step in task_meta.steps %}
              <li>
                <strong>{{ step.name }}</strong>
                {% if step.description %}<span class="text-muted ms-1">— {{ step.description }}</span>{% endif %}
              </li>
              {% endfor %}
            </ol>
          </td>
        </tr>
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
        {% if ds_entity %}
        <tr>
          <td class="text-muted">{{ kind_labels_singular.dataset|default:"Dataset" }}</td>
          <td>
            {% if run_entity and model_entity and model_run_entity %}
              <a href="{% url 'project_dataset_detail' entity.pk run_entity.pk model_entity.pk model_run_entity.pk ds_entity.pk %}">{{ ds_entity.current_version.metadata.name|default:ds_entity.name }}</a>
            {% else %}
              {{ ds_entity.current_version.metadata.name|default:ds_entity.name }}
            {% endif %}
          </td>
        </tr>
        {% endif %}
        {% if model_run_entity %}
        <tr>
          <td class="text-muted">{{ kind_labels_singular.model_run|default:"Model Run" }}</td>
          <td>
            {% if model_entity %}
              <a href="{% url 'project_model_run_detail' entity.pk model_entity.pk model_run_entity.pk %}">{{ model_run_entity.current_version.metadata.name|default:model_run_entity.name }}</a>
            {% else %}
              {{ model_run_entity.current_version.metadata.name|default:model_run_entity.name }}
            {% endif %}
          </td>
        </tr>
        {% endif %}
        {% if model_entity %}
        <tr>
          <td class="text-muted">{{ kind_labels_singular.model|default:"Model" }}</td>
          <td><a href="{% url 'project_model_detail' entity.pk model_entity.pk %}">{{ model_entity.current_version.metadata.name|default:model_entity.name }}</a></td>
        </tr>
        {% endif %}
        {% if run_entity %}
        <tr>
          <td class="text-muted">{{ kind_labels_singular.project_run|default:"Project Run" }}</td>
          <td><a href="{% url 'project_run_detail' entity.pk run_entity.pk %}">{{ run_entity.current_version.metadata.name|default:run_entity.name }}</a></td>
        </tr>
        {% endif %}
      </tbody>
    </table>
  </div>

</div>
{% endblock %}
```

- [ ] **Step 7: Run the detail tests — expect PASS**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_detail_get_200 pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_detail_shows_task_name pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_detail_shows_label pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_detail_no_permission_raises_403 pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_detail_task_not_in_project_raises_404 pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_detail_can_delete_shown_for_editor pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_detail_delete_hidden_for_viewer --settings pipes.settings.local
```

Expected: 7 tests pass.

- [ ] **Step 8: Commit**

```bash
git add pipes/family/views/ProjectTaskDetailView.py \
        pipes/family/views/__init__.py \
        pipes/family/urls.py \
        pipes/family/templates/project-task-detail.html \
        pipes/family/tests/test_project_task_views.py
git commit -m "feat: add ProjectTaskDetailView and project-task-detail template"
```

---

## Task 3: ProjectTaskDeleteView + tests

**Files:**
- Create: `pipes/family/views/ProjectTaskDeleteView.py`
- Modify: `pipes/family/views/__init__.py` (add one import)
- Modify: `pipes/family/urls.py` (add one URL pattern + import)
- Modify: `pipes/family/tests/test_project_task_views.py` (add delete tests)

**Interfaces:**
- Consumes: `ProjectTaskViewsTest` fixture from Tasks 1–2; URL name `project_task_detail` from Task 2.
- Produces: `ProjectTaskDeleteView` class; URL name `project_task_delete` at `project/<int:project_pk>/tasks/<int:task_pk>/delete/`; POST-only view that deletes the task entity and redirects to `project_task_list`.

- [ ] **Step 1: Add delete tests to test_project_task_views.py**

Append to `ProjectTaskViewsTest` class:

```python
    # --- Delete view ---

    def test_delete_removes_task_entity(self):
        url = reverse('project_task_delete', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Entity.objects.filter(pk=self.task.pk).exists())

    def test_delete_redirects_to_task_list(self):
        url = reverse('project_task_delete', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        response = self.client.post(url)
        self.assertRedirects(response, reverse('project_task_list', kwargs={'pk': self.project.pk}))

    def test_delete_editor_can_delete(self):
        self.client.force_login(self.editor_user)
        url = reverse('project_task_delete', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Entity.objects.filter(pk=self.task.pk).exists())

    def test_delete_viewer_forbidden(self):
        self.client.force_login(self.viewer_user)
        url = reverse('project_task_delete', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        self.assertEqual(self.client.post(url).status_code, 403)

    def test_delete_task_not_in_project_raises_404(self):
        other_project = make_entity('default', 'project', 'other2', self.user,
            metadata={'name': 'other2', 'title': 'O', 'scheduled_start': '2025-01-01',
                      'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}})
        ct = ContentType.objects.get_for_model(Entity)
        admin_role = AccessRole.objects.get(name='Admin')
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct,
            object_id=other_project.pk, role=admin_role,
        )
        url = reverse('project_task_delete', kwargs={
            'project_pk': other_project.pk,
            'task_pk': self.task.pk,
        })
        self.assertEqual(self.client.post(url).status_code, 404)
```

- [ ] **Step 2: Run failing delete tests**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_delete_removes_task_entity --settings pipes.settings.local
```

Expected: `ERROR` — `project_task_delete` URL not found.

- [ ] **Step 3: Implement ProjectTaskDeleteView**

Create `pipes/family/views/ProjectTaskDeleteView.py`:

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


class ProjectTaskDeleteView(LoginRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=3):
            raise PermissionDenied

        # IDOR guard: task must be downstream of this project
        task = get_object_or_404(
            downstream(project).filter(kind='task'),
            pk=kwargs['task_pk'],
        )

        name = task.current_version.metadata.get('name', task.name) if task.current_version else task.name

        with transaction.atomic():
            # Tasks are leaf nodes — no downstream children, just delete entity + its own relationships
            EntityRelationship.objects.filter(
                Q(source=task) | Q(target=task)
            ).delete()
            task.delete()

        messages.success(request, f'"{name}" deleted.')
        return redirect(reverse('project_task_list', kwargs={'pk': project.pk}))
```

- [ ] **Step 4: Add import to views/__init__.py**

Append to `pipes/family/views/__init__.py`:

```python
from .ProjectTaskDeleteView import ProjectTaskDeleteView
```

- [ ] **Step 5: Register URL in urls.py**

Add to the import in `urls.py`:
```python
from pipes.family.views import (
    ...
    ProjectTaskDeleteView,
)
```

Add URL pattern after the task detail pattern:
```python
path("project/<int:project_pk>/tasks/<int:task_pk>/delete/",
     ProjectTaskDeleteView.as_view(), name="project_task_delete"),
```

- [ ] **Step 6: Run all delete tests — expect PASS**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_delete_removes_task_entity pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_delete_redirects_to_task_list pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_delete_editor_can_delete pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_delete_viewer_forbidden pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_delete_task_not_in_project_raises_404 --settings pipes.settings.local
```

Expected: 5 tests pass.

- [ ] **Step 7: Run full test suite for this file**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_task_views --settings pipes.settings.local
```

Expected: all tests pass (16 total).

- [ ] **Step 8: Commit**

```bash
git add pipes/family/views/ProjectTaskDeleteView.py \
        pipes/family/views/__init__.py \
        pipes/family/urls.py \
        pipes/family/tests/test_project_task_views.py
git commit -m "feat: add ProjectTaskDeleteView"
```

---

## Task 4: Wire sidebar + add inline tasks to dataset detail

**Files:**
- Modify: `pipes/family/templates/project-left-sidebar.html`
- Modify: `pipes/family/templates/project-dataset-detail.html`
- Modify: `pipes/family/views/ProjectDatasetDetailView.py` (add tasks to context)

**Interfaces:**
- Consumes: URL name `project_task_list` and `project_task_detail` from Tasks 1–2; `ProjectDatasetDetailView` passes `tasks` list to template.
- Produces: sidebar Tasks link is live; dataset detail shows inline tasks table with status badges.

- [ ] **Step 1: Wire the sidebar Tasks link**

In `pipes/family/templates/project-left-sidebar.html`, find the Tasks `<a>` tag (currently `href="#"`):

```html
      <a href="#" class="nav-link {% if request.resolver_match.url_name == 'project_task_list' %}active{% endif %}" title="Tasks" data-bs-toggle="tooltip" data-bs-placement="right">
```

Replace with:

```html
      <a href="{% url 'project_task_list' entity.pk %}" class="nav-link {% if request.resolver_match.url_name == 'project_task_list' or request.resolver_match.url_name == 'project_task_detail' %}active{% endif %}" title="{{ kind_labels.task|default:'Tasks' }}" data-bs-toggle="tooltip" data-bs-placement="right">
```

Also update the label span on the same element from the hardcoded "Tasks" to use the kind label:

```html
        <i class="fa-solid fa-list-ul"></i><span class="nav-label">{{ kind_labels.task|default:"Tasks" }}</span>
```

- [ ] **Step 2: Add tasks to ProjectDatasetDetailView context**

In `pipes/family/views/ProjectDatasetDetailView.py`, add the tasks query before the `return render(...)` call. The current end of the `get` method looks like:

```python
        ds_meta = dataset.current_version.metadata if dataset.current_version else {}

        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, project, min_level=4)

        return render(request, 'project-dataset-detail.html', {
```

Add the tasks query between `is_admin` and `return render`:

```python
        ds_meta = dataset.current_version.metadata if dataset.current_version else {}

        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, project, min_level=4)

        # Fetch tasks that require this dataset (dataset is source, task is target)
        task_ids = dataset.outgoing_relationships.filter(
            label='requires'
        ).values_list('target_id', flat=True)
        from django.db.models import Prefetch
        from pipes.domain.models import EntityVersion
        task_entities = list(
            Entity.objects.filter(pk__in=task_ids, kind='task')
            .prefetch_related(
                Prefetch('versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions')
            )
        )
        tasks = []
        for t in task_entities:
            tmeta = t.current_versions[0].metadata if t.current_versions else {}
            tasks.append({
                'entity': t,
                'name': tmeta.get('name', t.name),
                'label': tmeta.get('label', ''),
                'status': tmeta.get('status', ''),
            })
        tasks.sort(key=lambda x: x['name'])

        return render(request, 'project-dataset-detail.html', {
```

Also add `'tasks': tasks,` to the context dict:

```python
        return render(request, 'project-dataset-detail.html', {
            'entity': project,
            'run_entity': project_run,
            'model_entity': model,
            'model_run_entity': model_run,
            'ds_entity': dataset,
            'ds_meta': ds_meta,
            'tasks': tasks,
            'list_url': reverse('project_list'),
            'family': project.family,
            'kind': project.kind,
            'is_admin': is_admin,
        })
```

- [ ] **Step 3: Add inline tasks table to project-dataset-detail.html**

In `pipes/family/templates/project-dataset-detail.html`, find the closing `</div>` just before `{% endblock %}` at the bottom (after the Context table `</div>`). Insert before that final `</div>`:

```html
  <h6 class="fw-semibold text-uppercase text-muted small mb-2 mt-5">
    <i class="fa-solid fa-list-ul me-1" style="color:#0079C2;"></i>{{ kind_labels.task|default:"Tasks" }}
  </h6>
  {% if tasks %}
  <div class="table-responsive mb-2">
    <table class="table table-sm k-table mb-0" style="table-layout:fixed;width:100%;">
      <colgroup>
        <col style="width:10%">
        <col style="width:30%">
        <col style="width:15%">
        <col style="width:15%">
        <col style="width:30%">
      </colgroup>
      <thead class="table-light">
        <tr>
          <th scope="col">Kind</th>
          <th scope="col">Name</th>
          <th scope="col">Label</th>
          <th scope="col">Status</th>
          <th scope="col">Created</th>
        </tr>
      </thead>
      <tbody>
        {% for t in tasks %}
        <tr>
          <td class="text-muted small">{{ kind_labels_singular.task|default:"Task" }}</td>
          <td class="fw-medium text-truncate">
            <a href="{% url 'project_task_detail' entity.pk t.entity.pk %}">{{ t.name }}</a>
          </td>
          <td class="text-muted small">{{ t.label|default:"—" }}</td>
          <td class="small">
            {% if t.status == "SUCCESS" %}
              <span class="badge" style="background-color:#7DA544;">SUCCESS</span>
            {% elif t.status == "RUNNING" %}
              <span class="badge" style="background-color:#0079C2;">RUNNING</span>
            {% elif t.status == "PENDING" %}
              <span class="badge" style="background-color:#FFC423;color:#333;">PENDING</span>
            {% elif t.status == "FAILURE" %}
              <span class="badge" style="background-color:#dc3545;">FAILURE</span>
            {% else %}
              <span class="text-muted">—</span>
            {% endif %}
          </td>
          <td class="text-muted small">{{ t.entity.created_at|date:"Y-m-d" }}</td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
  {% else %}
  <p class="text-muted small mb-4">No {{ kind_labels.task|default:"tasks" }} yet.</p>
  {% endif %}
```

- [ ] **Step 4: Add a test for the inline tasks section**

Append to `ProjectTaskViewsTest` class in `test_project_task_views.py`:

```python
    # --- Inline tasks on dataset detail ---

    def test_dataset_detail_shows_inline_task(self):
        url = reverse('project_dataset_detail', kwargs={
            'project_pk': self.project.pk,
            'run_pk': self.project_run.pk,
            'model_pk': self.model.pk,
            'model_run_pk': self.model_run.pk,
            'ds_pk': self.dataset.pk,
        })
        self.assertContains(self.client.get(url), 'task1')

    def test_dataset_detail_empty_tasks_message(self):
        # dataset with no tasks
        dataset2 = make_entity('default', 'dataset', 'ds2', self.user,
            metadata={'name': 'ds2', 'version': '1.0', 'description': '',
                      'scenarios': [], 'registration_author': {'email': 'a@b.com'},
                      'source_code': {'location': ''}})
        EntityRelationship.objects.create(
            source=self.model_run, target=dataset2, label='produced', created_by=self.user)
        url = reverse('project_dataset_detail', kwargs={
            'project_pk': self.project.pk,
            'run_pk': self.project_run.pk,
            'model_pk': self.model.pk,
            'model_run_pk': self.model_run.pk,
            'ds_pk': dataset2.pk,
        })
        self.assertContains(self.client.get(url), 'No')
```

- [ ] **Step 5: Run the new tests — expect PASS**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_dataset_detail_shows_inline_task pipes.family.tests.test_project_task_views.ProjectTaskViewsTest.test_dataset_detail_empty_tasks_message --settings pipes.settings.local
```

Expected: 2 tests pass.

- [ ] **Step 6: Run existing dataset view tests to confirm no regressions**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_dataset_views --settings pipes.settings.local
```

Expected: all existing tests pass.

- [ ] **Step 7: Run the full task test suite**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_task_views --settings pipes.settings.local
```

Expected: 18 tests pass.

- [ ] **Step 8: Commit**

```bash
git add pipes/family/templates/project-left-sidebar.html \
        pipes/family/templates/project-dataset-detail.html \
        pipes/family/views/ProjectDatasetDetailView.py \
        pipes/family/tests/test_project_task_views.py
git commit -m "feat: wire task sidebar link and add inline tasks to dataset detail"
```
