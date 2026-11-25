# ProjectRunListView Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extract the project runs table from `ProjectOverviewView` into a dedicated `ProjectRunListView`, add it to the left sidebar, and replace the overview card with a lightweight count summary.

**Architecture:** New `ProjectRunListView` follows the exact `ProjectTeamListView` pattern. The query logic moves unchanged from `ProjectOverviewView`. The overview view is simplified to pass only a count integer. One new URL, one new view, one new template, one new test file.

**Tech Stack:** Django 6.0.x, Django templates, Bootstrap 5, Font Awesome

## Global Constraints

- Run all tests with: `docker compose exec app python manage.py test <path> --settings pipes.settings.local`
- Never use `.venv` or `pyenv` — always use the Docker `app` container
- URL name: `project_run_list`
- Pattern: mirror `ProjectTeamListView` / `ProjectModelListView` exactly

---

## File Map

| Action | File |
|--------|------|
| New | `pipes/family/views/project/ProjectRunListView.py` |
| New | `pipes/family/templates/project/project-run-list.html` |
| New | `pipes/family/tests/test_project_run_list_view.py` |
| Modify | `pipes/family/views/project/__init__.py` |
| Modify | `pipes/family/views/__init__.py` |
| Modify | `pipes/family/urls.py` |
| Modify | `pipes/family/views/project/ProjectOverviewView.py` |
| Modify | `pipes/family/templates/project/project-overview.html` |
| Modify | `pipes/family/templates/project/project-left-sidebar.html` |

---

## Task 1: ProjectRunListView — tests + view + template + URL

**Files:**
- Create: `pipes/family/tests/test_project_run_list_view.py`
- Create: `pipes/family/views/project/ProjectRunListView.py`
- Create: `pipes/family/templates/project/project-run-list.html`
- Modify: `pipes/family/views/project/__init__.py`
- Modify: `pipes/family/views/__init__.py`
- Modify: `pipes/family/urls.py`

**Interfaces:**
- Produces: URL name `project_run_list` at `GET /project/<pk>/runs/`
- Produces: context `{entity, family, kind, list_url, project_runs}` where each `project_runs` item is `{entity, meta, model_count}`

- [ ] **Step 1: Write failing tests**

Create `pipes/family/tests/test_project_run_list_view.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.domain.models import Entity, EntityVersion, EntityRelationship


def make_project(user=None):
    e = Entity.objects.create(family='default', kind='project', name='proj1', created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': 'Test Project', 'title': '', 'description': 'A project',
            'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'organization': 'Org'},
            'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
        },
    )
    return e


def make_run(project, name, description='', scheduled_start='2024-01-01', scheduled_end='2024-06-30', user=None):
    e = Entity.objects.create(family='default', kind='project_run', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name, 'description': description,
            'scheduled_start': scheduled_start, 'scheduled_end': scheduled_end,
        },
    )
    EntityRelationship.objects.create(source=project, target=e, label='runs')
    return e


def make_model(name, user=None):
    e = Entity.objects.create(family='default', kind='model', name=name, created_by=user)
    EntityVersion.objects.create(entity=e, version=1, is_current=True, metadata={'name': name})
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectRunListViewTest(TestCase):

    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.viewer_role
        )
        self.url = reverse('project_run_list', kwargs={'pk': self.project.pk})
        self.client.force_login(self.user)

    def test_returns_200_with_no_runs(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['project_runs']), [])

    def test_returns_runs_linked_via_runs_edge(self):
        run = make_run(self.project, 'Run1', description='First run')
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['project_runs']), 1)
        self.assertEqual(response.context['project_runs'][0]['meta']['name'], 'Run1')

    def test_model_count_is_correct(self):
        run = make_run(self.project, 'Run1')
        model_a = make_model('ModelA')
        model_b = make_model('ModelB')
        EntityRelationship.objects.create(source=run, target=model_a, label='requires')
        EntityRelationship.objects.create(source=run, target=model_b, label='requires')
        response = self.client.get(self.url)
        self.assertEqual(response.context['project_runs'][0]['model_count'], 2)

    def test_run_with_no_models_has_zero_count(self):
        make_run(self.project, 'Run1')
        response = self.client.get(self.url)
        self.assertEqual(response.context['project_runs'][0]['model_count'], 0)

    def test_does_not_return_runs_from_other_projects(self):
        other_project = make_project(self.user)
        make_run(other_project, 'OtherRun')
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['project_runs']), [])

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_unauthorized_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.force_login(other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)
```

- [ ] **Step 2: Run tests — confirm they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_run_list_view --settings pipes.settings.local 2>&1 | tail -8
```

Expected: `NoReverseMatch` for `project_run_list`.

- [ ] **Step 3: Write the view**

Create `pipes/family/views/project/ProjectRunListView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity, EntityRelationship, EntityVersion


class ProjectRunListView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=1):
            raise PermissionDenied

        run_entities = Entity.objects.filter(
            incoming_relationships__source=entity,
            incoming_relationships__label='runs',
        ).prefetch_related(
            Prefetch(
                'versions',
                queryset=EntityVersion.objects.filter(is_current=True),
                to_attr='current_versions',
            )
        ).order_by('name')

        model_count_map = {
            row['source_id']: row['n']
            for row in EntityRelationship.objects
            .filter(source__in=run_entities, label='requires')
            .values('source_id')
            .annotate(n=Count('id'))
        }

        project_runs = [
            {
                'entity': run,
                'meta': run.current_versions[0].metadata if run.current_versions else {},
                'model_count': model_count_map.get(run.pk, 0),
            }
            for run in run_entities
        ]

        return render(request, 'project/project-run-list.html', {
            'entity': entity,
            'family': entity.family,
            'kind': entity.kind,
            'list_url': reverse('project_list'),
            'project_runs': project_runs,
        })
```

- [ ] **Step 4: Register in `__init__.py` files**

Edit `pipes/family/views/project/__init__.py`:

```python
from .ProjectDeleteView import ProjectDeleteView
from .ProjectListView import ProjectListView
from .ProjectMilestoneListView import ProjectMilestoneListView
from .ProjectModelDetailView import ProjectModelDetailView
from .ProjectModelListView import ProjectModelListView
from .ProjectOverviewView import ProjectOverviewView
from .ProjectPipelineView import ProjectPipelineView
from .ProjectRunDetailView import ProjectRunDetailView
from .ProjectRunListView import ProjectRunListView
from .ProjectTeamDetailView import ProjectTeamDetailView
from .ProjectTeamListView import ProjectTeamListView
from .ProjectTimelineView import ProjectTimelineView
```

Also add `ProjectRunListView` to `pipes/family/views/__init__.py` following the existing re-export pattern there.

- [ ] **Step 5: Add URL to `pipes/family/urls.py`**

Add `ProjectRunListView` to the import and add the URL after the timeline URL:

```python
from pipes.family.views import (
    ProjectDeleteView,
    ProjectListView,
    ProjectModelDetailView,
    ProjectModelListView,
    ProjectOverviewView,
    ProjectPipelineView,
    ProjectRunDetailView,
    ProjectRunListView,
    ProjectTimelineView,
    ProjectMilestoneListView,
    ProjectTeamDetailView,
    ProjectTeamListView,
)

# Add inside urlpatterns after entity_timeline:
path("project/<int:pk>/runs/",
     ProjectRunListView.as_view(), name="project_run_list"),
```

- [ ] **Step 6: Run tests — expect TemplateDoesNotExist**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_run_list_view --settings pipes.settings.local 2>&1 | tail -8
```

Expected: `TemplateDoesNotExist: project/project-run-list.html`.

- [ ] **Step 7: Create the template**

Create `pipes/family/templates/project/project-run-list.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}Project Runs — PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/family.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
      <li class="breadcrumb-item"><a href="{{ list_url }}">Projects</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_overview' entity.pk %}">Project({{ entity.name }})</a></li>
      <li class="breadcrumb-item active" aria-current="page">Project Runs</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "project/project-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  <div class="mb-4">
    <h4 class="mb-1 fw-semibold">Project Runs</h4>
    <p class="text-muted small mb-0">Project runs for Project({{ entity.name }})</p>
  </div>

  {% if project_runs %}
  <div class="table-responsive">
    <table class="table k-table" style="table-layout:fixed;width:100%;">
      <colgroup>
        <col style="width:20%">
        <col style="width:30%">
        <col style="width:10%">
        <col style="width:15%">
        <col style="width:15%">
        <col style="width:10%">
      </colgroup>
      <thead>
        <tr>
          <th scope="col">Name</th>
          <th scope="col">Description</th>
          <th scope="col" class="text-center">Models</th>
          <th scope="col">Start</th>
          <th scope="col">End</th>
          <th scope="col"></th>
        </tr>
      </thead>
      <tbody>
        {% for run in project_runs %}
        <tr>
          <td class="fw-medium text-truncate">
            <a href="{% url 'project_run_detail' entity.pk run.entity.pk %}">{{ run.meta.name|default:run.entity.name }}</a>
          </td>
          <td class="text-muted text-truncate">{{ run.meta.description|default:"—" }}</td>
          <td class="text-center">{{ run.model_count }}</td>
          <td class="text-muted">{{ run.meta.scheduled_start|slice:":10"|default:"—" }}</td>
          <td class="text-muted">{{ run.meta.scheduled_end|slice:":10"|default:"—" }}</td>
          <td>
            <a href="{% url 'project_run_detail' entity.pk run.entity.pk %}" class="btn btn-sm btn-outline-secondary" title="View project run">
              <i class="fa-solid fa-arrow-up-right-from-square"></i>
            </a>
          </td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
  {% else %}
  <p class="text-muted small">No project runs yet.</p>
  {% endif %}

</div>
{% endblock %}
```

- [ ] **Step 8: Run tests — all should pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_run_list_view --settings pipes.settings.local 2>&1 | tail -8
```

Expected: 7/7 pass.

- [ ] **Step 9: Commit**

```bash
git add pipes/family/views/project/ProjectRunListView.py \
        pipes/family/views/project/__init__.py \
        pipes/family/views/__init__.py \
        pipes/family/urls.py \
        pipes/family/templates/project/project-run-list.html \
        pipes/family/tests/test_project_run_list_view.py
git commit -m "feat: add ProjectRunListView with tests and template"
```

---

## Task 2: Simplify ProjectOverviewView + wire sidebar

**Files:**
- Modify: `pipes/family/views/project/ProjectOverviewView.py`
- Modify: `pipes/family/templates/project/project-overview.html`
- Modify: `pipes/family/templates/project/project-left-sidebar.html`

**Interfaces:**
- Consumes: `project_run_list` URL name (from Task 1)
- `ProjectOverviewView` now passes `project_runs_count: int` instead of `project_runs: list`

- [ ] **Step 1: Simplify `ProjectOverviewView`**

In `pipes/family/views/project/ProjectOverviewView.py`, replace the full project runs query block (lines 31–59) with a single count query. The full updated file:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import collaborators_context, user_has_role_on_object
from pipes.domain.models import Entity, EntityVersion
from pipes.domain.utils import downstream
from pipes.family.models import FamilyKind


class ProjectOverviewView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=1):
            raise PermissionDenied

        ctx = {'entity': entity}
        ctx.update(collaborators_context(request, entity,
            add_url_name='entity_access_group_add',
            revoke_url_name='entity_access_group_revoke',
        ))
        ctx['kind'] = entity.kind
        ctx['family'] = entity.family
        ctx['list_url'] = reverse('project_list')
        ctx['source_configs'] = entity.configs.order_by('-created_at')
        ctx['source_diagrams'] = entity.diagrams.order_by('-created_at')

        # Count of project runs (full list lives on ProjectRunListView)
        ctx['project_runs_count'] = Entity.objects.filter(
            incoming_relationships__source=entity,
            incoming_relationships__label='runs',
        ).count()

        # Descendants by kind — for delete confirmation modal (admins only)
        if ctx.get('is_admin'):
            family_kinds = {
                (fk.family_id, fk.kind): fk.label_plural
                for fk in FamilyKind.objects.filter(family=entity.family)
            }
            descendants_by_kind = {}
            for d in downstream(entity).prefetch_related(
                Prefetch('versions', queryset=EntityVersion.objects.filter(is_current=True), to_attr='current_versions')
            ):
                label = family_kinds.get((d.family, d.kind), d.kind)
                meta = d.current_versions[0].metadata if d.current_versions else {}
                descendants_by_kind.setdefault(label, []).append({
                    'name': d.name,
                    'family': d.family,
                    'description': (meta.get('description') or '')[:60],
                })
            ctx['descendants_by_kind'] = descendants_by_kind

        return render(request, 'project/project-overview.html', ctx)
```

- [ ] **Step 2: Run overview tests — should still pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_overview_view --settings pipes.settings.local 2>&1 | tail -8
```

Expected: all pass (the overview tests don't assert on project runs context).

- [ ] **Step 3: Replace the Project Runs card in the overview template**

In `pipes/family/templates/project/project-overview.html`, replace the entire Project Runs card block (the `<!-- Project Runs -->` comment through the closing `</div>` tag of the card, lines 222–271) with:

```html
      <!-- Project Runs -->
      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header border-bottom" style="background-color:#eef4e4;">
          <h6 class="mb-0 fw-semibold">
            <i class="fa-solid fa-rotate me-2" style="color:#0079C2;"></i>Project Runs
          </h6>
          <p class="text-muted mb-0 mt-1" style="font-size:0.75rem;">
            {{ project_runs_count }} run{{ project_runs_count|pluralize }} in this project
          </p>
        </div>
        <div class="card-body small">
          {% if project_runs_count %}
          <a href="{% url 'project_run_list' entity.pk %}" class="text-decoration-none" style="color:#0079C2;">
            View all <i class="fa-solid fa-arrow-right ms-1" style="font-size:0.7rem;"></i>
          </a>
          {% else %}
          <p class="text-muted mb-0">No project runs yet.</p>
          {% endif %}
        </div>
      </div>
```

- [ ] **Step 4: Add Project Runs link to the left sidebar**

In `pipes/family/templates/project/project-left-sidebar.html`, add the Project Runs `<li>` between the Pipeline and Timeline items in the Project section:

```html
    <li class="nav-item mb-1">
      <a href="{% url 'project_run_list' entity.pk %}" class="nav-link {% if request.resolver_match.url_name == 'project_run_list' or request.resolver_match.url_name == 'project_run_detail' %}active{% endif %}" title="Project Runs" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-rotate"></i><span class="nav-label">Project Runs</span>
      </a>
    </li>
```

- [ ] **Step 5: Run full family test suite**

```bash
docker compose exec app python manage.py test pipes.family --settings pipes.settings.local 2>&1 | tail -8
```

Expected: all tests pass.

- [ ] **Step 6: Commit**

```bash
git add pipes/family/views/project/ProjectOverviewView.py \
        pipes/family/templates/project/project-overview.html \
        pipes/family/templates/project/project-left-sidebar.html
git commit -m "feat: simplify ProjectOverviewView, add Project Runs sidebar link and overview summary"
```
