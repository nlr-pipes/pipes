# Project Model List + Detail Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `ProjectModelListView` and `ProjectModelDetailView` to the project sub-navigation, following the exact `ProjectTeamListView` / `ProjectTeamDetailView` pattern.

**Architecture:** Two new view files and two new templates mirror the team pattern exactly. The list queries `downstream(project).filter(kind='model')`, and the detail page additionally resolves the affiliated team via the reverse `affiliated` relationship. The left sidebar Models link is wired to the new list URL.

**Tech Stack:** Django 4.x, Django templates, Bootstrap 5, Font Awesome, PostgreSQL recursive CTE via `pipes.domain.utils.downstream`

---

## File Map

| Action | File |
|--------|------|
| New | `pipes/family/views/project/ProjectModelListView.py` |
| New | `pipes/family/views/project/ProjectModelDetailView.py` |
| New | `pipes/family/templates/project/project-model-list.html` |
| New | `pipes/family/templates/project/project-model-detail.html` |
| New | `pipes/family/tests/test_project_model_list_view.py` |
| New | `pipes/family/tests/test_project_model_detail_view.py` |
| Modify | `pipes/family/views/project/__init__.py` |
| Modify | `pipes/family/urls.py` |
| Modify | `pipes/family/templates/project/project-left-sidebar.html` |

---

## Task 1: ProjectModelListView — tests + implementation

**Files:**
- Create: `pipes/family/tests/test_project_model_list_view.py`
- Create: `pipes/family/views/project/ProjectModelListView.py`
- Modify: `pipes/family/views/project/__init__.py`
- Modify: `pipes/family/urls.py`

- [ ] **Step 1: Write the failing tests**

Create `pipes/family/tests/test_project_model_list_view.py`:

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


def make_model_entity(name, type='Capacity Expansion', description='A model',
                      scheduled_start='2024-01-01', scheduled_end='2024-12-31', user=None):
    e = Entity.objects.create(family='default', kind='model', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name,
            'type': type,
            'description': description,
            'scheduled_start': scheduled_start,
            'scheduled_end': scheduled_end,
        },
    )
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectModelListViewTest(TestCase):

    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.viewer_role
        )
        self.url = reverse('project_model_list', kwargs={'pk': self.project.pk})
        self.client.force_login(self.user)

    def test_returns_200_with_no_models(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['models']), [])

    def test_returns_models_linked_via_contains(self):
        model = make_model_entity('SolarModel', type='Capacity Expansion', description='Solar model')
        EntityRelationship.objects.create(source=self.project, target=model, label='_contains')
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['models']), 1)
        self.assertEqual(response.context['models'][0]['name'], 'SolarModel')
        self.assertEqual(response.context['models'][0]['type'], 'Capacity Expansion')
        self.assertEqual(response.context['models'][0]['description'], 'Solar model')

    def test_models_sorted_by_name(self):
        m1 = make_model_entity('Zebra')
        m2 = make_model_entity('Alpha')
        EntityRelationship.objects.create(source=self.project, target=m1, label='_contains')
        EntityRelationship.objects.create(source=self.project, target=m2, label='_contains')
        response = self.client.get(self.url)
        names = [m['name'] for m in response.context['models']]
        self.assertEqual(names, ['Alpha', 'Zebra'])

    def test_does_not_return_models_from_other_projects(self):
        other_project = make_project(self.user)
        other_model = make_model_entity('OtherModel')
        EntityRelationship.objects.create(source=other_project, target=other_model, label='_contains')
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['models']), [])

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

- [ ] **Step 2: Run tests to confirm they fail (URL not yet defined)**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_model_list_view --settings pipes.settings.local
```

Expected: errors about `NoReverseMatch` for `project_model_list`.

- [ ] **Step 3: Write the view**

Create `pipes/family/views/project/ProjectModelListView.py`:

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


class ProjectModelListView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=1):
            raise PermissionDenied

        model_entities = list(
            downstream(entity)
            .filter(kind='model')
            .prefetch_related(
                Prefetch(
                    'versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions',
                )
            )
        )

        models = []
        for m in model_entities:
            meta = m.current_versions[0].metadata if m.current_versions else {}
            models.append({
                'entity': m,
                'name': meta.get('name', m.name),
                'type': meta.get('type', ''),
                'description': meta.get('description', ''),
                'scheduled_start': meta.get('scheduled_start', ''),
                'scheduled_end': meta.get('scheduled_end', ''),
            })

        models.sort(key=lambda m: m['name'])

        return render(request, 'project/project-model-list.html', {
            'entity': entity,
            'family': entity.family,
            'kind': entity.kind,
            'list_url': reverse('project_list'),
            'models': models,
        })
```

- [ ] **Step 4: Register the view in `__init__.py`**

Edit `pipes/family/views/project/__init__.py` — add the new import:

```python
from .ProjectDeleteView import ProjectDeleteView
from .ProjectListView import ProjectListView
from .ProjectMilestoneListView import ProjectMilestoneListView
from .ProjectModelListView import ProjectModelListView
from .ProjectOverviewView import ProjectOverviewView
from .ProjectPipelineView import ProjectPipelineView
from .ProjectTeamDetailView import ProjectTeamDetailView
from .ProjectTeamListView import ProjectTeamListView
from .ProjectTimelineView import ProjectTimelineView
```

- [ ] **Step 5: Add the URL and import in `pipes/family/urls.py`**

Add `ProjectModelListView` to the import line and add the URL pattern:

```python
from pipes.family.views import (
    ProjectDeleteView,
    ProjectListView,
    ProjectModelListView,
    ProjectOverviewView,
    ProjectPipelineView,
    ProjectTimelineView,
    ProjectMilestoneListView,
    ProjectTeamDetailView,
    ProjectTeamListView,
)

# Add inside urlpatterns, after the timeline URL:
path("project/<int:pk>/models/",
     ProjectModelListView.as_view(), name="project_model_list"),
```

- [ ] **Step 6: Run tests — expect failures about missing template**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_model_list_view --settings pipes.settings.local
```

Expected: errors about `TemplateDoesNotExist: project/project-model-list.html`.

- [ ] **Step 7: Create the list template**

Create `pipes/family/templates/project/project-model-list.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}Models — PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/family.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
      <li class="breadcrumb-item"><a href="{{ list_url }}">{{ entity.kind|capfirst }}s</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_overview' entity.pk %}">Project({{ entity.name }})</a></li>
      <li class="breadcrumb-item active" aria-current="page">Models</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "project/project-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  <div class="mb-4">
    <h4 class="mb-1 fw-semibold">Models</h4>
    <p class="text-muted small mb-0">Models for Project({{ entity.name }})</p>
  </div>

  {% if models %}
  <div class="table-responsive">
    <table class="table k-table" style="table-layout:fixed;width:100%;">
      <colgroup>
        <col style="width:20%">
        <col style="width:15%">
        <col style="width:35%">
        <col style="width:30%">
      </colgroup>
      <thead>
        <tr>
          <th scope="col">Name</th>
          <th scope="col">Type</th>
          <th scope="col">Description</th>
          <th scope="col">Schedule</th>
        </tr>
      </thead>
      <tbody>
        {% for model in models %}
        <tr>
          <td class="fw-medium text-truncate">
            <a href="{% url 'project_model_detail' entity.pk model.entity.pk %}">{{ model.name }}</a>
          </td>
          <td class="text-muted text-truncate">{{ model.type|default:"—" }}</td>
          <td class="text-muted text-truncate">{{ model.description|default:"—" }}</td>
          <td class="text-muted">
            {% if model.scheduled_start and model.scheduled_end %}
              {{ model.scheduled_start }} – {{ model.scheduled_end }}
            {% else %}
              —
            {% endif %}
          </td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
  {% else %}
  <p class="text-muted small">No models yet.</p>
  {% endif %}

</div>
{% endblock %}
```

- [ ] **Step 8: Run tests — all should pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_model_list_view --settings pipes.settings.local
```

Expected: all 6 tests pass.

- [ ] **Step 9: Commit**

```bash
git add pipes/family/views/project/ProjectModelListView.py \
        pipes/family/views/project/__init__.py \
        pipes/family/urls.py \
        pipes/family/templates/project/project-model-list.html \
        pipes/family/tests/test_project_model_list_view.py
git commit -m "feat: add ProjectModelListView with tests and template"
```

---

## Task 2: ProjectModelDetailView — tests + implementation

**Files:**
- Create: `pipes/family/tests/test_project_model_detail_view.py`
- Create: `pipes/family/views/project/ProjectModelDetailView.py`
- Modify: `pipes/family/views/project/__init__.py`
- Modify: `pipes/family/urls.py`

- [ ] **Step 1: Write the failing tests**

Create `pipes/family/tests/test_project_model_detail_view.py`:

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


def make_model_entity(name, type='Capacity Expansion', description='A model',
                      modeling_team='Alpha Team', scheduled_start='2024-01-01',
                      scheduled_end='2024-12-31', user=None):
    e = Entity.objects.create(family='default', kind='model', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name,
            'type': type,
            'description': description,
            'modeling_team': modeling_team,
            'scheduled_start': scheduled_start,
            'scheduled_end': scheduled_end,
        },
    )
    return e


def make_team(name, user=None):
    e = Entity.objects.create(family='default', kind='team', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'description': '', 'members': []},
    )
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectModelDetailViewTest(TestCase):

    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.viewer_role
        )
        self.model = make_model_entity(
            'SolarModel', type='Capacity Expansion', description='Solar capacity model'
        )
        EntityRelationship.objects.create(source=self.project, target=self.model, label='_contains')
        self.url = reverse('project_model_detail', kwargs={
            'project_pk': self.project.pk,
            'model_pk': self.model.pk,
        })
        self.client.force_login(self.user)

    def test_returns_200(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_context_has_project_and_model(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['entity'].pk, self.project.pk)
        self.assertEqual(response.context['model_entity'].pk, self.model.pk)

    def test_context_has_metadata(self):
        response = self.client.get(self.url)
        meta = response.context['model_meta']
        self.assertEqual(meta['name'], 'SolarModel')
        self.assertEqual(meta['type'], 'Capacity Expansion')
        self.assertEqual(meta['description'], 'Solar capacity model')

    def test_no_affiliated_team_returns_none(self):
        response = self.client.get(self.url)
        self.assertIsNone(response.context['affiliated_team'])

    def test_context_has_affiliated_team(self):
        team = make_team('Alpha Team')
        EntityRelationship.objects.create(source=self.project, target=team, label='_contains')
        EntityRelationship.objects.create(source=team, target=self.model, label='affiliated')
        response = self.client.get(self.url)
        self.assertIsNotNone(response.context['affiliated_team'])
        self.assertEqual(response.context['affiliated_team'].name, 'Alpha Team')

    def test_model_not_under_project_returns_404(self):
        other_project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=other_project.pk, role=self.viewer_role
        )
        url = reverse('project_model_detail', kwargs={
            'project_pk': other_project.pk,
            'model_pk': self.model.pk,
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
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_model_detail_view --settings pipes.settings.local
```

Expected: errors about `NoReverseMatch` for `project_model_detail`.

- [ ] **Step 3: Write the view**

Create `pipes/family/views/project/ProjectModelDetailView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity
from pipes.domain.utils import downstream


class ProjectModelDetailView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied

        model = get_object_or_404(
            downstream(project).filter(kind='model'),
            pk=kwargs['model_pk'],
        )

        meta = model.current_version.metadata if model.current_version else {}

        affiliated_team = Entity.objects.filter(
            outgoing_relationships__target=model,
            outgoing_relationships__label='affiliated',
            kind='team',
        ).first()

        return render(request, 'project/project-model-detail.html', {
            'entity': project,
            'family': project.family,
            'kind': project.kind,
            'list_url': reverse('project_list'),
            'model_entity': model,
            'model_meta': meta,
            'affiliated_team': affiliated_team,
        })
```

- [ ] **Step 4: Register the view in `__init__.py`**

Edit `pipes/family/views/project/__init__.py`:

```python
from .ProjectDeleteView import ProjectDeleteView
from .ProjectListView import ProjectListView
from .ProjectMilestoneListView import ProjectMilestoneListView
from .ProjectModelDetailView import ProjectModelDetailView
from .ProjectModelListView import ProjectModelListView
from .ProjectOverviewView import ProjectOverviewView
from .ProjectPipelineView import ProjectPipelineView
from .ProjectTeamDetailView import ProjectTeamDetailView
from .ProjectTeamListView import ProjectTeamListView
from .ProjectTimelineView import ProjectTimelineView
```

- [ ] **Step 5: Add the URL and import in `pipes/family/urls.py`**

The full updated `pipes/family/urls.py`:

```python
from django.urls import path

from pipes.family.apis.PipelineLoadAPI import PipelineLoadAPI
from pipes.family.apis.PipelineSaveAPI import PipelineSaveAPI
from pipes.family.apis.PipelineMetadataAPI import PipelineMetadataAPI
from pipes.family.views import (
    ProjectDeleteView,
    ProjectListView,
    ProjectModelDetailView,
    ProjectModelListView,
    ProjectOverviewView,
    ProjectPipelineView,
    ProjectTimelineView,
    ProjectMilestoneListView,
    ProjectTeamDetailView,
    ProjectTeamListView,
)


urlpatterns = [
    path("api/pipeline/<int:project_pk>/",
         PipelineLoadAPI.as_view(), name="api_pipeline_load"),
    path("api/pipeline/<int:project_pk>/save/",
         PipelineSaveAPI.as_view(), name="api_pipeline_save"),
    path("api/pipeline/metadata/<int:entity_pk>/",
         PipelineMetadataAPI.as_view(), name="api_pipeline_metadata"),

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
    path("project/<int:pk>/models/",
         ProjectModelListView.as_view(), name="project_model_list"),
    path("project/<int:project_pk>/models/<int:model_pk>/",
         ProjectModelDetailView.as_view(), name="project_model_detail"),
    path("project/<int:pk>/teams/",
         ProjectTeamListView.as_view(), name="project_team_list"),
    path("project/<int:project_pk>/teams/<int:team_pk>/",
         ProjectTeamDetailView.as_view(), name="project_team_detail"),
    path("project/<int:pk>/delete/",
         ProjectDeleteView.as_view(), name="project_delete"),
]
```

- [ ] **Step 6: Run tests — expect failure about missing template**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_model_detail_view --settings pipes.settings.local
```

Expected: errors about `TemplateDoesNotExist: project/project-model-detail.html`.

- [ ] **Step 7: Create the detail template**

Create `pipes/family/templates/project/project-model-detail.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}Model({{ model_meta.name }}) — PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/family.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
      <li class="breadcrumb-item"><a href="{{ list_url }}">{{ entity.kind|capfirst }}s</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_overview' entity.pk %}">Project({{ entity.name }})</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_model_list' entity.pk %}">Models</a></li>
      <li class="breadcrumb-item active" aria-current="page">Model({{ model_meta.name }})</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "project/project-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  <div class="mb-4">
    <h4 class="mb-1 fw-semibold">{{ model_meta.name }}</h4>
    {% if model_meta.description %}
      <p class="text-muted small mb-0">{{ model_meta.description }}</p>
    {% endif %}
  </div>

  <h6 class="fw-semibold text-uppercase text-muted small mb-3">
    <i class="fa-solid fa-circle-info me-1" style="color:#0079C2;"></i>Model Details
  </h6>
  <div class="table-responsive mb-5">
    <table class="table k-table" style="table-layout:fixed;width:100%;">
      <colgroup>
        <col style="width:25%">
        <col style="width:75%">
      </colgroup>
      <tbody>
        <tr>
          <th scope="row">Name</th>
          <td>{{ model_meta.name|default:"—" }}</td>
        </tr>
        <tr>
          <th scope="row">Display Name</th>
          <td>{{ model_meta.display_name|default:"—" }}</td>
        </tr>
        <tr>
          <th scope="row">Type</th>
          <td>{{ model_meta.type|default:"—" }}</td>
        </tr>
        <tr>
          <th scope="row">Modeling Team</th>
          <td>{{ model_meta.modeling_team|default:"—" }}</td>
        </tr>
        <tr>
          <th scope="row">Scheduled Start</th>
          <td>{{ model_meta.scheduled_start|default:"—" }}</td>
        </tr>
        <tr>
          <th scope="row">Scheduled End</th>
          <td>{{ model_meta.scheduled_end|default:"—" }}</td>
        </tr>
        <tr>
          <th scope="row">Assumptions</th>
          <td>
            {% if model_meta.assumptions %}
              <ul class="mb-0 ps-3">
                {% for a in model_meta.assumptions %}
                  <li>{{ a }}</li>
                {% endfor %}
              </ul>
            {% else %}
              —
            {% endif %}
          </td>
        </tr>
        <tr>
          <th scope="row">Expected Scenarios</th>
          <td>
            {% if model_meta.expected_scenarios %}
              {{ model_meta.expected_scenarios|join:", " }}
            {% else %}
              —
            {% endif %}
          </td>
        </tr>
        <tr>
          <th scope="row">Scenario Mappings</th>
          <td>
            {% if model_meta.scenario_mappings %}
              <ul class="mb-0 ps-3">
                {% for sm in model_meta.scenario_mappings %}
                  <li>{{ sm.model_scenario }} → {{ sm.project_scenarios|join:", " }}</li>
                {% endfor %}
              </ul>
            {% else %}
              —
            {% endif %}
          </td>
        </tr>
      </tbody>
    </table>
  </div>

  <h6 class="fw-semibold text-uppercase text-muted small mb-2">
    <i class="fa-solid fa-user-group me-1" style="color:#0079C2;"></i>Affiliated Team
  </h6>
  {% if affiliated_team %}
    <p class="mb-0">
      <a href="{% url 'project_team_detail' entity.pk affiliated_team.pk %}">{{ affiliated_team.name }}</a>
    </p>
  {% else %}
    <p class="text-muted small">—</p>
  {% endif %}

</div>
{% endblock %}
```

- [ ] **Step 8: Run all model tests — all should pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_model_detail_view --settings pipes.settings.local
```

Expected: all 8 tests pass.

- [ ] **Step 9: Commit**

```bash
git add pipes/family/views/project/ProjectModelDetailView.py \
        pipes/family/views/project/__init__.py \
        pipes/family/urls.py \
        pipes/family/templates/project/project-model-detail.html \
        pipes/family/tests/test_project_model_detail_view.py
git commit -m "feat: add ProjectModelDetailView with tests and template"
```

---

## Task 3: Wire left sidebar Models link

**Files:**
- Modify: `pipes/family/templates/project/project-left-sidebar.html`

- [ ] **Step 1: Update the Models nav link**

In `pipes/family/templates/project/project-left-sidebar.html`, replace the `href="#"` on the Models link (line 31):

```html
    <li class="nav-item mb-1">
      <a href="{% url 'project_model_list' entity.pk %}" class="nav-link {% if request.resolver_match.url_name == 'project_model_list' or request.resolver_match.url_name == 'project_model_detail' %}active{% endif %}" title="Models" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-cubes"></i><span class="nav-label">Models</span>
      </a>
    </li>
```

- [ ] **Step 2: Run the full family test suite**

```bash
docker compose exec app python manage.py test pipes.family --settings pipes.settings.local
```

Expected: all tests pass (no regressions).

- [ ] **Step 3: Commit**

```bash
git add pipes/family/templates/project/project-left-sidebar.html
git commit -m "feat: wire Models nav link in project left sidebar"
```
