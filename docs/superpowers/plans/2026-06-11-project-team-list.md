# Project Team List Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a `/project/<pk>/teams/` page that lists all teams belonging to a project, using a new `_contains` graph edge for direct project ownership.

**Architecture:** Introduce `_contains` as a generic `EntityRelationship` label for direct project→child ownership. `ConfigSubmitAPI` writes this edge when creating teams. `ProjectTeamListView` queries teams via `downstream(project).filter(kind='team')`, then bulk-fetches affiliated models for the table.

**Tech Stack:** Django class-based views, PostgreSQL recursive CTE (`downstream()`), Django templates, Bootstrap 5, Font Awesome.

---

## File Map

| Action | File | Responsibility |
|--------|------|----------------|
| Modify | `pipes/config/apis/ConfigSubmitAPI.py` | Write `_contains` edge project→team on submit |
| Create | `pipes/family/views/project/ProjectTeamListView.py` | View: query teams + affiliated models, RBAC |
| Modify | `pipes/family/views/project/__init__.py` | Export `ProjectTeamListView` |
| Modify | `pipes/family/urls.py` | Register `project_team_list` URL |
| Create | `pipes/family/templates/project/project-team-list.html` | Table template |
| Modify | `pipes/family/templates/project/project-left-sidebar.html` | Fix Teams nav link from `#` to real URL |
| Create | `pipes/family/tests/test_project_team_list_view.py` | Tests for the view |

---

## Task 1: Write `_contains` edge in ConfigSubmitAPI

**Files:**
- Modify: `pipes/config/apis/ConfigSubmitAPI.py`
- Test: `pipes/config/tests/test_submit_api.py`

- [ ] **Step 1: Write the failing test**

Open `pipes/config/tests/test_submit_api.py`. Add this test inside the existing test class (look for `class ConfigSubmitAPITest`):

```python
def test_submit_creates_contains_edge_for_team(self):
    """project →[_contains]→ team edge is written on submit."""
    payload = {
        'name': 'test-config',
        'format': 'TOML',
        'content': (
            '[project]\n'
            'name = "proj1"\n'
            'description = ""\n'
            'owner = {email = "a@b.com", first_name = "A", last_name = "B", organization = "Org"}\n'
            'scheduled_start = "2024-01-01"\n'
            'scheduled_end = "2024-12-31"\n'
            '\n'
            '[[teams]]\n'
            'name = "team1"\n'
            'description = "First team"\n'
        ),
    }
    response = self.client.post(self.url, payload, format='json')
    self.assertEqual(response.status_code, 201)

    from pipes.domain.models import Entity, EntityRelationship
    project_pk = response.data['entity_id']
    project = Entity.objects.get(pk=project_pk)
    team = Entity.objects.get(family='default', kind='team', name='team1')

    self.assertTrue(
        EntityRelationship.objects.filter(
            source=project, target=team, label='_contains'
        ).exists(),
        "Expected project →[_contains]→ team edge",
    )
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_submit_api --settings pipes.settings.local -v 2
```

Expected: FAIL — `AssertionError: Expected project →[_contains]→ team edge`

- [ ] **Step 3: Add `_contains` edge in ConfigSubmitAPI**

Open `pipes/config/apis/ConfigSubmitAPI.py`. In the `# Teams` block (around line 106), add the `_link` call after creating each team entity:

```python
# Teams — team 'affiliated' model + project '_contains' team
team_entities = {}
for t in vd['teams']:
    team_entity = _create_entity('team', t)
    team_entities[t.name] = team_entity
    _link(project_entity, '_contains', team_entity)
```

- [ ] **Step 4: Run test to verify it passes**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_submit_api --settings pipes.settings.local -v 2
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/config/apis/ConfigSubmitAPI.py pipes/config/tests/test_submit_api.py
git commit -m "feat: write project →[_contains]→ team edge on config submit"
```

---

## Task 2: Create ProjectTeamListView

**Files:**
- Create: `pipes/family/views/project/ProjectTeamListView.py`
- Create: `pipes/family/tests/test_project_team_list_view.py`

- [ ] **Step 1: Write the failing tests**

Create `pipes/family/tests/test_project_team_list_view.py`:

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


class ProjectTeamListViewTest(TestCase):

    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.viewer_role
        )
        self.url = reverse('project_team_list', kwargs={'pk': self.project.pk})
        self.client.force_login(self.user)

    def test_returns_200_with_no_teams(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['teams']), [])

    def test_returns_teams_linked_via_contains(self):
        team = make_team('Alpha Team', members=[{'email': 'x@y.com', 'first_name': 'X', 'last_name': 'Y', 'organization': 'Org'}])
        EntityRelationship.objects.create(source=self.project, target=team, label='_contains')
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['teams']), 1)
        self.assertEqual(response.context['teams'][0]['name'], 'Alpha Team')
        self.assertEqual(response.context['teams'][0]['member_count'], 1)

    def test_team_without_affiliated_model_shows_empty_models(self):
        team = make_team('Solo Team')
        EntityRelationship.objects.create(source=self.project, target=team, label='_contains')
        response = self.client.get(self.url)
        self.assertEqual(response.context['teams'][0]['affiliated_models'], [])

    def test_team_with_affiliated_model(self):
        team = make_team('Model Team')
        model = make_model_entity('SolarModel')
        EntityRelationship.objects.create(source=self.project, target=team, label='_contains')
        EntityRelationship.objects.create(source=team, target=model, label='affiliated')
        response = self.client.get(self.url)
        models = response.context['teams'][0]['affiliated_models']
        self.assertEqual(len(models), 1)
        self.assertEqual(models[0].name, 'SolarModel')

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_unauthorized_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.force_login(other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_does_not_return_teams_from_other_projects(self):
        other_project = make_project(self.user)
        other_team = make_team('Other Team')
        EntityRelationship.objects.create(source=other_project, target=other_team, label='_contains')
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['teams']), [])
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_team_list_view --settings pipes.settings.local -v 2
```

Expected: FAIL — `NoReverseMatch` for `project_team_list`

- [ ] **Step 3: Create ProjectTeamListView**

Create `pipes/family/views/project/ProjectTeamListView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.domain.utils import downstream


class ProjectTeamListView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=1):
            raise PermissionDenied

        team_entities = list(
            downstream(entity)
            .filter(kind='team')
            .prefetch_related(
                Prefetch(
                    'versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions',
                )
            )
        )

        # Bulk-fetch affiliated models for all teams — no N+1
        affiliated_rels = EntityRelationship.objects.filter(
            source__in=team_entities,
            label='affiliated',
        ).select_related('target')

        models_by_team = {}
        for rel in affiliated_rels:
            models_by_team.setdefault(rel.source_id, []).append(rel.target)

        teams = []
        for team in team_entities:
            meta = team.current_versions[0].metadata if team.current_versions else {}
            teams.append({
                'entity': team,
                'name': meta.get('name', team.name),
                'description': meta.get('description', ''),
                'member_count': len(meta.get('members', [])),
                'affiliated_models': models_by_team.get(team.pk, []),
            })

        teams.sort(key=lambda t: t['name'])

        return render(request, 'project/project-team-list.html', {
            'entity': entity,
            'teams': teams,
        })
```

- [ ] **Step 4: Export from `__init__.py`**

Open `pipes/family/views/project/__init__.py` and add:

```python
from .ProjectDeleteView import ProjectDeleteView
from .ProjectListView import ProjectListView
from .ProjectMilestoneListView import ProjectMilestoneListView
from .ProjectOverviewView import ProjectOverviewView
from .ProjectPipelineView import ProjectPipelineView
from .ProjectTeamListView import ProjectTeamListView
from .ProjectTimelineView import ProjectTimelineView
```

- [ ] **Step 5: Register URL in `pipes/family/urls.py`**

Open `pipes/family/urls.py`. Add the import and URL:

```python
from pipes.family.views import (
    ProjectDeleteView,
    ProjectListView,
    ProjectOverviewView,
    ProjectPipelineView,
    ProjectTimelineView,
    ProjectMilestoneListView,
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
    path("project/<int:pk>/delete/",
         ProjectDeleteView.as_view(), name="project_delete"),
]
```

- [ ] **Step 6: Run tests — expect template not found error**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_team_list_view --settings pipes.settings.local -v 2
```

Expected: FAIL — `TemplateDoesNotExist: project/project-team-list.html`

- [ ] **Step 7: Commit view and URL (template comes next)**

```bash
git add pipes/family/views/project/ProjectTeamListView.py \
        pipes/family/views/project/__init__.py \
        pipes/family/urls.py \
        pipes/family/tests/test_project_team_list_view.py
git commit -m "feat: add ProjectTeamListView and register project_team_list URL"
```

---

## Task 3: Create template and fix sidebar

**Files:**
- Create: `pipes/family/templates/project/project-team-list.html`
- Modify: `pipes/family/templates/project/project-left-sidebar.html`

- [ ] **Step 1: Create the template**

Create `pipes/family/templates/project/project-team-list.html`:

```html
{% extends "base.html" %}
{% load static %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/family.css' %}">
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_list' %}">Projects</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_overview' entity.pk %}">Project({{ entity.current_version.metadata.name|default:entity.name }})</a></li>
      <li class="breadcrumb-item active" aria-current="page">Teams</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "project/project-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  <div class="mb-4">
    <h4 class="mb-1 fw-semibold">Teams</h4>
    <p class="text-muted small mb-0">Teams for Project({{ entity.current_version.metadata.name|default:entity.name }})</p>
  </div>

  {% if teams %}
  <div class="table-responsive">
    <table class="table k-table" style="table-layout:fixed;width:100%;">
      <colgroup>
        <col style="width:20%">
        <col style="width:30%">
        <col style="width:40%">
        <col style="width:10%">
      </colgroup>
      <thead>
        <tr>
          <th scope="col">Name</th>
          <th scope="col">Description</th>
          <th scope="col">Affiliated Models</th>
          <th scope="col"># Members</th>
        </tr>
      </thead>
      <tbody>
        {% for team in teams %}
        <tr>
          <td class="fw-medium text-truncate">{{ team.name }}</td>
          <td class="text-muted text-truncate">{{ team.description|default:"—" }}</td>
          <td>
            {% if team.affiliated_models %}
              {% for model in team.affiliated_models %}
                <a href="#">{{ model.name }}</a>{% if not forloop.last %}, {% endif %}
              {% endfor %}
            {% else %}
              <span class="text-muted">—</span>
            {% endif %}
          </td>
          <td>{{ team.member_count }}</td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
  {% else %}
  <p class="text-muted small">No teams yet.</p>
  {% endif %}

</div>
{% endblock %}
```

- [ ] **Step 2: Fix the Teams nav link in the left sidebar**

Open `pipes/family/templates/project/project-left-sidebar.html`. Find the Teams `<a>` tag (currently `href="#"`) and update it:

```html
<a href="{% url 'project_team_list' entity.pk %}" class="nav-link {% if request.resolver_match.url_name == 'project_team_list' %}active{% endif %}" title="Teams" data-bs-toggle="tooltip" data-bs-placement="right">
  <i class="fa-solid fa-user-group"></i><span class="nav-label">Teams</span>
</a>
```

- [ ] **Step 3: Run all tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_team_list_view --settings pipes.settings.local -v 2
```

Expected: All tests PASS

- [ ] **Step 4: Also run the config submit tests to make sure nothing is broken**

```bash
docker compose exec app python manage.py test pipes.config.tests --settings pipes.settings.local -v 2
```

Expected: All tests PASS

- [ ] **Step 5: Commit**

```bash
git add pipes/family/templates/project/project-team-list.html \
        pipes/family/templates/project/project-left-sidebar.html
git commit -m "feat: add project team list template and fix sidebar Teams link"
```

---

## Self-Review

**Spec coverage check:**
- ✅ `_contains` edge written by `ConfigSubmitAPI` (Task 1)
- ✅ `ProjectTeamListView` with RBAC min_level=1 (Task 2)
- ✅ URL `project/<pk>/teams/` named `project_team_list` (Task 2)
- ✅ Table columns: Name, Description, Affiliated Models (linked), # Members (Task 3)
- ✅ Breadcrumb: `MyProject › Projects › Project(<name>) › Teams` (Task 3)
- ✅ Project name as context subtitle above table (Task 3)
- ✅ Affiliated model links are `href="#"` placeholders (Task 3)
- ✅ Empty state: "No teams yet." (Task 3)
- ✅ Sidebar Teams link fixed from `#` to real URL (Task 3)
- ✅ ADR note: `_contains` label documented in spec — ADR 0004 update is out of scope for this plan but flagged in the spec

**Placeholder scan:** No TBDs. All code is complete.

**Type consistency:** `teams` context list uses `{'entity', 'name', 'description', 'member_count', 'affiliated_models'}` — consistent across view (Task 2) and template (Task 3).
