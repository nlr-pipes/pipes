# Project Team Detail Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a `/project/<project_pk>/teams/<team_pk>/` detail page for a team, and link team names in the teams list table.

**Architecture:** `ProjectTeamDetailView` fetches the project for RBAC/context, then uses `downstream(project).filter(kind='team')` to scope the team lookup (404 if team not under project). Affiliated models fetched in one bulk query. Team list template updated to link team names.

**Tech Stack:** Django class-based views, PostgreSQL recursive CTE (`downstream()`), Django templates, Bootstrap 5, Font Awesome.

---

## File Map

| Action | File | Responsibility |
|--------|------|----------------|
| Create | `pipes/family/views/project/ProjectTeamDetailView.py` | View: fetch project + scoped team, RBAC, affiliated models |
| Modify | `pipes/family/views/project/__init__.py` | Export `ProjectTeamDetailView` |
| Modify | `pipes/family/urls.py` | Register `project_team_detail` URL |
| Create | `pipes/family/templates/project/project-team-detail.html` | Detail page template |
| Modify | `pipes/family/templates/project/project-team-list.html` | Link team name to detail page |
| Create | `pipes/family/tests/test_project_team_detail_view.py` | Tests for the view |

---

## Task 1: Create ProjectTeamDetailView, URL, and tests

**Files:**
- Create: `pipes/family/views/project/ProjectTeamDetailView.py`
- Modify: `pipes/family/views/project/__init__.py`
- Modify: `pipes/family/urls.py`
- Create: `pipes/family/tests/test_project_team_detail_view.py`

- [ ] **Step 1: Create the test file**

Create `pipes/family/tests/test_project_team_detail_view.py`:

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
            'name': 'Hydrogen Analysis', 'title': '', 'description': 'A project',
            'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'organization': 'Org'},
            'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
        },
    )
    return e


def make_team(name, members=None, description='', user=None):
    e = Entity.objects.create(family='default', kind='team', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'description': description, 'members': members or []},
    )
    return e


def make_model_entity(name, user=None):
    e = Entity.objects.create(family='default', kind='model', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'description': ''},
    )
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectTeamDetailViewTest(TestCase):

    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.viewer_role
        )
        self.team = make_team(
            'Alpha Team',
            description='Alpha description',
            members=[{'email': 'x@y.com', 'first_name': 'X', 'last_name': 'Y', 'organization': 'Org'}],
        )
        EntityRelationship.objects.create(source=self.project, target=self.team, label='_contains')
        self.url = reverse('project_team_detail', kwargs={
            'project_pk': self.project.pk,
            'team_pk': self.team.pk,
        })
        self.client.force_login(self.user)

    def test_returns_200(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_context_has_project_and_team(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['entity'].pk, self.project.pk)
        self.assertEqual(response.context['team_entity'].pk, self.team.pk)

    def test_context_has_metadata(self):
        response = self.client.get(self.url)
        meta = response.context['team_meta']
        self.assertEqual(meta['name'], 'Alpha Team')
        self.assertEqual(meta['description'], 'Alpha description')
        self.assertEqual(len(meta['members']), 1)

    def test_context_has_affiliated_models(self):
        model = make_model_entity('SolarModel')
        EntityRelationship.objects.create(source=self.team, target=model, label='affiliated')
        response = self.client.get(self.url)
        self.assertEqual(len(response.context['affiliated_models']), 1)
        self.assertEqual(list(response.context['affiliated_models'])[0].name, 'SolarModel')

    def test_team_not_under_project_returns_404(self):
        other_project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=other_project.pk, role=self.viewer_role
        )
        url = reverse('project_team_detail', kwargs={
            'project_pk': other_project.pk,
            'team_pk': self.team.pk,
        })
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_unauthorized_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.force_login(other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_no_affiliated_models_returns_empty(self):
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['affiliated_models']), [])
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_team_detail_view --settings pipes.settings.local -v 2
```

Expected: FAIL — `NoReverseMatch` for `project_team_detail`

- [ ] **Step 3: Create the view**

Create `pipes/family/views/project/ProjectTeamDetailView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity
from pipes.domain.utils import downstream


class ProjectTeamDetailView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied

        team = get_object_or_404(
            downstream(project).filter(kind='team'),
            pk=kwargs['team_pk'],
        )

        meta = team.current_version.metadata if team.current_version else {}

        affiliated_models = Entity.objects.filter(
            incoming_relationships__source=team,
            incoming_relationships__label='affiliated',
        )

        return render(request, 'project/project-team-detail.html', {
            'entity': project,
            'family': project.family,
            'kind': project.kind,
            'list_url': reverse('project_list'),
            'team_entity': team,
            'team_meta': meta,
            'affiliated_models': affiliated_models,
        })
```

- [ ] **Step 4: Export from `__init__.py`**

Open `pipes/family/views/project/__init__.py` and replace its entire content with:

```python
from .ProjectDeleteView import ProjectDeleteView
from .ProjectListView import ProjectListView
from .ProjectMilestoneListView import ProjectMilestoneListView
from .ProjectOverviewView import ProjectOverviewView
from .ProjectPipelineView import ProjectPipelineView
from .ProjectTeamDetailView import ProjectTeamDetailView
from .ProjectTeamListView import ProjectTeamListView
from .ProjectTimelineView import ProjectTimelineView
```

- [ ] **Step 5: Register URL in `pipes/family/urls.py`**

Open `pipes/family/urls.py` and replace its entire content with:

```python
from django.urls import path

from pipes.family.views import (
    ProjectDeleteView,
    ProjectListView,
    ProjectOverviewView,
    ProjectPipelineView,
    ProjectTimelineView,
    ProjectMilestoneListView,
    ProjectTeamDetailView,
    ProjectTeamListView,
)


urlpatterns = [
    path("myproject/projects/",
         ProjectListView.as_view(), name="project_list",
         kwargs={'family': 'default', 'kind': 'project'}),
    path("myproject/milestones/",
         ProjectMilestoneListView.as_view(), name="project_milestone_list"),
    path("project/<int:pk>/overview/",
         ProjectOverviewView.as_view(), name="project_overview"),
    path("project/<int:pk>/pipeline/",
         ProjectPipelineView.as_view(), name="entity_pipeline"),
    path("project/<int:pk>/timeline/",
         ProjectTimelineView.as_view(), name="entity_timeline"),
    path("project/<int:pk>/teams/",
         ProjectTeamListView.as_view(), name="project_team_list"),
    path("project/<int:project_pk>/teams/<int:team_pk>/",
         ProjectTeamDetailView.as_view(), name="project_team_detail"),
    path("project/<int:pk>/delete/",
         ProjectDeleteView.as_view(), name="project_delete"),
]
```

- [ ] **Step 6: Run tests — expect TemplateDoesNotExist**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_team_detail_view --settings pipes.settings.local -v 2
```

Expected: FAIL — `TemplateDoesNotExist: project/project-team-detail.html` (auth/403 tests pass)

- [ ] **Step 7: Commit**

```bash
git add pipes/family/views/project/ProjectTeamDetailView.py \
        pipes/family/views/project/__init__.py \
        pipes/family/urls.py \
        pipes/family/tests/test_project_team_detail_view.py
git commit -m "feat: add ProjectTeamDetailView and register project_team_detail URL"
```

---

## Task 2: Create template and link team names in list

**Files:**
- Create: `pipes/family/templates/project/project-team-detail.html`
- Modify: `pipes/family/templates/project/project-team-list.html`

- [ ] **Step 1: Create the detail template**

Create `pipes/family/templates/project/project-team-detail.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}Team({{ team_meta.name }}) — PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/family.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
      <li class="breadcrumb-item"><a href="{{ list_url }}">{{ entity.kind|capfirst }}s</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_overview' entity.pk %}">Project({{ entity.name }})</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_team_list' entity.pk %}">Teams</a></li>
      <li class="breadcrumb-item active" aria-current="page">Team({{ team_meta.name }})</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "project/project-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  <div class="mb-4">
    <h4 class="mb-1 fw-semibold">{{ team_meta.name }}</h4>
    {% if team_meta.description %}
      <p class="text-muted small mb-0">{{ team_meta.description }}</p>
    {% endif %}
  </div>

  <h6 class="fw-semibold text-uppercase text-muted small mb-2">
    <i class="fa-solid fa-users me-1" style="color:#0079C2;"></i>Members
  </h6>
  {% if team_meta.members %}
  <div class="table-responsive mb-5">
    <table class="table k-table" style="table-layout:fixed;width:100%;">
      <colgroup>
        <col style="width:20%">
        <col style="width:20%">
        <col style="width:35%">
        <col style="width:25%">
      </colgroup>
      <thead>
        <tr>
          <th scope="col">First Name</th>
          <th scope="col">Last Name</th>
          <th scope="col">Email</th>
          <th scope="col">Organization</th>
        </tr>
      </thead>
      <tbody>
        {% for member in team_meta.members %}
        <tr>
          <td>{{ member.first_name|default:"—" }}</td>
          <td>{{ member.last_name|default:"—" }}</td>
          <td class="text-muted">{{ member.email|default:"—" }}</td>
          <td class="text-muted">{{ member.organization|default:"—" }}</td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
  {% else %}
  <p class="text-muted small mb-5">No members listed.</p>
  {% endif %}

  <h6 class="fw-semibold text-uppercase text-muted small mb-2">
    <i class="fa-solid fa-cubes me-1" style="color:#0079C2;"></i>Affiliated Models
  </h6>
  {% if affiliated_models %}
  <ul class="list-unstyled mb-0">
    {% for model in affiliated_models %}
    <li class="mb-1"><a href="#">{{ model.name }}</a></li>
    {% endfor %}
  </ul>
  {% else %}
  <p class="text-muted small">No affiliated models.</p>
  {% endif %}

</div>
{% endblock %}
```

- [ ] **Step 2: Link team names in the list template**

Open `pipes/family/templates/project/project-team-list.html`. Find the Name column cell:

```html
          <td class="fw-medium text-truncate">{{ team.name }}</td>
```

Replace it with:

```html
          <td class="fw-medium text-truncate"><a href="{% url 'project_team_detail' entity.pk team.entity.pk %}">{{ team.name }}</a></td>
```

- [ ] **Step 3: Run all detail view tests**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_team_detail_view --settings pipes.settings.local -v 2
```

Expected: All 8 tests PASS

- [ ] **Step 4: Run team list tests to confirm no regressions**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_team_list_view --settings pipes.settings.local -v 2
```

Expected: All 7 tests PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/family/templates/project/project-team-detail.html \
        pipes/family/templates/project/project-team-list.html
git commit -m "feat: add project team detail template and link team names in list"
```

---

## Self-Review

**Spec coverage:**
- ✅ URL `project/<int:project_pk>/teams/<int:team_pk>/` named `project_team_detail` (Task 1)
- ✅ RBAC min_level=1 on project (Task 1)
- ✅ Security: `downstream(project).filter(kind='team')` scopes team lookup → 404 if not under project (Task 1)
- ✅ `team_meta` contains name, description, members (Task 1)
- ✅ `affiliated_models` queryset (Task 1)
- ✅ Breadcrumb: `MyProject › Projects › Project(<name>) › Teams › Team(<team name>)` (Task 2)
- ✅ `{% block title %}Team(<name>) — PIPES{% endblock %}` (Task 2)
- ✅ Members table: First Name, Last Name, Email, Organization (Task 2)
- ✅ Empty state for members: "No members listed." (Task 2)
- ✅ Affiliated models list with `href="#"` placeholders (Task 2)
- ✅ Empty state for models: "No affiliated models." (Task 2)
- ✅ Left sidebar `project-left-sidebar.html` included (Task 2)
- ✅ Team list name column linked to detail page (Task 2)

**Placeholder scan:** No TBDs. All code complete.

**Type consistency:** `team_meta` (dict from `metadata`), `team_entity` (Entity), `affiliated_models` (QuerySet) — consistent across view (Task 1) and template (Task 2).
