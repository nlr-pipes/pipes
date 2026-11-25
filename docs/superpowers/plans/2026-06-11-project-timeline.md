# Project Timeline Rewrite Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rewrite `ProjectTimelineView` and `project-timeline.html` to render a Frappe Gantt chart with project, project run, and model bars, plus a milestones table below the chart.

**Architecture:** The view queries project runs and models in 3 bulk queries (no N+1), serializes them as a flat JSON task list, and passes milestones separately. The template renders the Gantt chart via the vendored `frappe-gantt.umd.js`, with color-coded bars by entity kind and a milestones table below.

**Tech Stack:** Django class-based views, Frappe Gantt v2 (vendored at `static/vendor/gantt/`), Django templates, Bootstrap 5.

---

## File Map

| Action | File | Responsibility |
|--------|------|----------------|
| Rewrite | `pipes/family/views/project/ProjectTimelineView.py` | RBAC, data queries, JSON serialization, milestones |
| Rewrite | `pipes/family/templates/project/project-timeline.html` | Gantt chart + milestones table |
| Rewrite | `pipes/family/tests/test_entity_pipeline_timeline_views.py` | Timeline view tests (drop old ?k= tests, add new) |

---

## Task 1: Rewrite ProjectTimelineView and tests

**Files:**
- Modify: `pipes/family/views/project/ProjectTimelineView.py`
- Modify: `pipes/family/tests/test_entity_pipeline_timeline_views.py`

- [ ] **Step 1: Replace test file contents**

Replace the entire contents of `pipes/family/tests/test_entity_pipeline_timeline_views.py` with:

```python
from datetime import date

from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.domain.models import Entity, EntityVersion, EntityRelationship


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_project(user=None, start='2024-01-01', end='2024-12-31', milestones=None):
    e = Entity.objects.create(family='default', kind='project', name='TestProject', created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': 'TestProject',
            'description': '',
            'title': '',
            'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'organization': 'Org'},
            'scheduled_start': start,
            'scheduled_end': end,
            'milestones': milestones or [],
        },
    )
    return e


def make_run(name, project, start='2024-02-01', end='2024-06-30'):
    e = Entity.objects.create(family='default', kind='project_run', name=name)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name, 'description': '',
            'scheduled_start': start, 'scheduled_end': end,
        },
    )
    EntityRelationship.objects.create(source=project, target=e, label='runs')
    return e


def make_model(name, run, start='2024-03-01', end='2024-05-31'):
    e = Entity.objects.create(family='default', kind='model', name=name)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name, 'description': '',
            'scheduled_start': start, 'scheduled_end': end,
        },
    )
    EntityRelationship.objects.create(source=run, target=e, label='requires')
    return e


class ProjectTimelineViewTest(TestCase):

    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.viewer_role
        )
        self.url = reverse('entity_timeline', kwargs={'pk': self.project.pk})
        self.client.force_login(self.user)

    def test_returns_200(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_unauthorized_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.force_login(other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_has_data_true_when_project_has_dates(self):
        response = self.client.get(self.url)
        self.assertTrue(response.context['has_data'])

    def test_tasks_json_contains_project_bar(self):
        import json
        response = self.client.get(self.url)
        tasks = json.loads(response.context['tasks_json'])
        project_tasks = [t for t in tasks if t['id'] == f'project-{self.project.pk}']
        self.assertEqual(len(project_tasks), 1)
        self.assertEqual(project_tasks[0]['custom_class'], 'gantt-bar-project')
        self.assertEqual(project_tasks[0]['start'], '2024-01-01')
        self.assertEqual(project_tasks[0]['end'], '2024-12-31')

    def test_tasks_json_contains_run_bar(self):
        import json
        run = make_run('Run Alpha', self.project)
        response = self.client.get(self.url)
        tasks = json.loads(response.context['tasks_json'])
        run_tasks = [t for t in tasks if t['id'] == f'run-{run.pk}']
        self.assertEqual(len(run_tasks), 1)
        self.assertEqual(run_tasks[0]['custom_class'], 'gantt-bar-run')
        self.assertEqual(run_tasks[0]['start'], '2024-02-01')

    def test_tasks_json_contains_model_bar(self):
        import json
        run = make_run('Run Alpha', self.project)
        model = make_model('ModelX', run)
        response = self.client.get(self.url)
        tasks = json.loads(response.context['tasks_json'])
        model_tasks = [t for t in tasks if t['id'] == f'model-{model.pk}']
        self.assertEqual(len(model_tasks), 1)
        self.assertEqual(model_tasks[0]['custom_class'], 'gantt-bar-model')
        self.assertEqual(model_tasks[0]['name'], 'Run Alpha / ModelX')

    def test_model_missing_dates_is_skipped(self):
        import json
        run = make_run('Run Beta', self.project)
        # Model with no scheduled dates
        e = Entity.objects.create(family='default', kind='model', name='NoDateModel')
        EntityVersion.objects.create(
            entity=e, version=1, is_current=True,
            metadata={'name': 'NoDateModel', 'description': ''},
        )
        EntityRelationship.objects.create(source=run, target=e, label='requires')
        response = self.client.get(self.url)
        tasks = json.loads(response.context['tasks_json'])
        self.assertFalse(any(t['id'] == f'model-{e.pk}' for t in tasks))

    def test_milestones_context(self):
        project = make_project(
            self.user,
            milestones=[
                {'name': 'Kickoff', 'date': '2024-03-01', 'description': 'Project start'},
                {'name': 'Review', 'date': '2023-12-01', 'description': 'Past review'},
            ],
        )
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=project.pk, role=self.viewer_role
        )
        url = reverse('entity_timeline', kwargs={'pk': project.pk})
        response = self.client.get(url)
        milestones = response.context['milestones']
        self.assertEqual(len(milestones), 2)
        # Sorted by date ascending
        self.assertEqual(milestones[0]['date'], '2023-12-01')
        self.assertTrue(milestones[0]['is_past'])
        self.assertFalse(milestones[1]['is_past'])

    def test_has_data_false_when_project_missing_dates(self):
        import json
        e = Entity.objects.create(family='default', kind='project', name='NoDates')
        EntityVersion.objects.create(
            entity=e, version=1, is_current=True,
            metadata={'name': 'NoDates', 'description': '', 'title': '',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'organization': 'Org'}},
        )
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.viewer_role
        )
        url = reverse('entity_timeline', kwargs={'pk': e.pk})
        response = self.client.get(url)
        self.assertFalse(response.context['has_data'])
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_entity_pipeline_timeline_views --settings pipes.settings.local -v 2
```

Expected: Multiple FAILs — old behavior (entity=None, `?k=` param) no longer tested; new tests fail because the view hasn't been rewritten yet.

- [ ] **Step 3: Rewrite ProjectTimelineView**

Replace the entire contents of `pipes/family/views/project/ProjectTimelineView.py` with:

```python
import json
from datetime import date

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity, EntityRelationship, EntityVersion


class ProjectTimelineView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=1):
            raise PermissionDenied

        project_meta = entity.current_version.metadata if entity.current_version else {}

        run_entities = list(
            Entity.objects.filter(
                incoming_relationships__source=entity,
                incoming_relationships__label='runs',
            ).prefetch_related(
                Prefetch(
                    'versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions',
                )
            ).order_by('name')
        )

        model_rels = EntityRelationship.objects.filter(
            source__in=run_entities,
            label='requires',
        ).select_related('source').prefetch_related(
            Prefetch(
                'target__versions',
                queryset=EntityVersion.objects.filter(is_current=True),
                to_attr='current_versions',
            )
        ).select_related('target')

        models_by_run = {}
        for rel in model_rels:
            models_by_run.setdefault(rel.source_id, []).append(rel.target)

        run_names = {
            run.pk: (run.current_versions[0].metadata.get('name', run.name)
                     if run.current_versions else run.name)
            for run in run_entities
        }

        tasks = []

        p_start = (project_meta.get('scheduled_start') or '')[:10]
        p_end = (project_meta.get('scheduled_end') or '')[:10]
        if p_start and p_end:
            tasks.append({
                'id': f'project-{entity.pk}',
                'name': project_meta.get('name', entity.name),
                'start': p_start,
                'end': p_end,
                'progress': 0,
                'custom_class': 'gantt-bar-project',
            })

        for run in run_entities:
            meta = run.current_versions[0].metadata if run.current_versions else {}
            r_start = (meta.get('scheduled_start') or '')[:10]
            r_end = (meta.get('scheduled_end') or '')[:10]
            if r_start and r_end:
                tasks.append({
                    'id': f'run-{run.pk}',
                    'name': meta.get('name', run.name),
                    'start': r_start,
                    'end': r_end,
                    'progress': 0,
                    'custom_class': 'gantt-bar-run',
                })

            for model in models_by_run.get(run.pk, []):
                m_meta = model.current_versions[0].metadata if model.current_versions else {}
                m_start = (m_meta.get('scheduled_start') or '')[:10]
                m_end = (m_meta.get('scheduled_end') or '')[:10]
                if m_start and m_end:
                    run_name = run_names.get(run.pk, run.name)
                    model_name = m_meta.get('name', model.name)
                    tasks.append({
                        'id': f'model-{model.pk}',
                        'name': f'{run_name} / {model_name}',
                        'start': m_start,
                        'end': m_end,
                        'progress': 0,
                        'custom_class': 'gantt-bar-model',
                    })

        today = date.today().isoformat()
        milestones = sorted(
            [
                {
                    'name': ms.get('name', ''),
                    'date': (ms.get('date') or '')[:10],
                    'description': ms.get('description', ''),
                    'is_past': (ms.get('date') or '')[:10] < today,
                }
                for ms in project_meta.get('milestones', [])
                if (ms.get('date') or '')[:10]
            ],
            key=lambda m: m['date'],
        )

        return render(request, 'project/project-timeline.html', {
            'entity': entity,
            'family': entity.family,
            'kind': entity.kind,
            'list_url': reverse('project_list'),
            'tasks_json': json.dumps(tasks),
            'has_data': bool(tasks),
            'milestones': milestones,
        })
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_entity_pipeline_timeline_views --settings pipes.settings.local -v 2
```

Expected: All tests PASS except those that need the template (TemplateDoesNotExist errors are acceptable here — template comes in Task 2).

- [ ] **Step 5: Commit**

```bash
git add pipes/family/views/project/ProjectTimelineView.py \
        pipes/family/tests/test_entity_pipeline_timeline_views.py
git commit -m "feat: rewrite ProjectTimelineView with project/run/model bars and milestones"
```

---

## Task 2: Rewrite project-timeline.html template

**Files:**
- Modify: `pipes/family/templates/project/project-timeline.html`

- [ ] **Step 1: Replace the template**

Replace the entire contents of `pipes/family/templates/project/project-timeline.html` with:

```html
{% extends "base.html" %}
{% load static %}

{% block title %}Timeline — PIPES{% endblock %}

{% block extra_styles %}
  <link rel="stylesheet" href="{% static 'css/family.css' %}">
  <link rel="stylesheet" href="{% static 'vendor/gantt/frappe-gantt.css' %}">
  <style>
    #gantt-here { border-radius: 6px; overflow: auto; }
    .gantt .bar-wrapper.gantt-bar-project .bar { fill: #0079C2; }
    .gantt .bar-wrapper.gantt-bar-project .bar-label { fill: #fff; }
    .gantt .bar-wrapper.gantt-bar-run .bar { fill: #7DA544; }
    .gantt .bar-wrapper.gantt-bar-run .bar-label { fill: #fff; }
    .gantt .bar-wrapper.gantt-bar-model .bar { fill: #00A3E4; }
    .gantt .bar-wrapper.gantt-bar-model .bar-label { fill: #fff; }
  </style>
{% endblock extra_styles %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
      <li class="breadcrumb-item"><a href="{{ list_url }}">{{ entity.kind|capfirst }}s</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_overview' entity.pk %}">Project({{ entity.name }})</a></li>
      <li class="breadcrumb-item active" aria-current="page">Timeline</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "project/project-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  <div class="d-flex justify-content-between align-items-center mb-4">
    <div>
      <h4 class="mb-1 fw-semibold">Timeline</h4>
      <p class="text-muted small mb-0">Schedule for Project({{ entity.name }})</p>
    </div>
    {% if has_data %}
    <div class="d-flex gap-2">
      <button class="btn btn-sm btn-outline-secondary" onclick="gantt.change_view_mode('Week')">Week</button>
      <button class="btn btn-sm btn-outline-secondary" onclick="gantt.change_view_mode('Month')">Month</button>
      <button class="btn btn-sm btn-outline-secondary" onclick="gantt.change_view_mode('Year')">Year</button>
    </div>
    {% endif %}
  </div>

  {% if has_data %}
  <div class="mb-3 d-flex gap-3 small">
    <span><span class="badge me-1" style="background:#0079C2;">&nbsp;&nbsp;</span> Project</span>
    <span><span class="badge me-1" style="background:#7DA544;">&nbsp;&nbsp;</span> Project Run</span>
    <span><span class="badge me-1" style="background:#00A3E4;">&nbsp;&nbsp;</span> Model</span>
  </div>
  <div id="gantt-here" class="mb-5"></div>
  {% else %}
  <p class="text-muted small mb-5">No schedule data available. Add scheduled dates and project runs to see the timeline.</p>
  {% endif %}

  <h6 class="fw-semibold text-uppercase text-muted small mb-2">
    <i class="fa-regular fa-flag me-1" style="color:#0079C2;"></i>Milestones
  </h6>
  {% if milestones %}
  <div class="table-responsive">
    <table class="table k-table" style="table-layout:fixed;width:100%;">
      <colgroup>
        <col style="width:12%">
        <col style="width:25%">
        <col style="width:63%">
      </colgroup>
      <thead>
        <tr>
          <th scope="col">Date</th>
          <th scope="col">Name</th>
          <th scope="col">Description</th>
        </tr>
      </thead>
      <tbody>
        {% for ms in milestones %}
        <tr {% if ms.is_past %}style="opacity:0.5;"{% endif %}>
          <td class="text-muted">{{ ms.date }}</td>
          <td class="fw-medium">{{ ms.name }}</td>
          <td class="text-muted">{{ ms.description|default:"—" }}</td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
  {% else %}
  <p class="text-muted small">No milestones defined.</p>
  {% endif %}

</div>
{% endblock content %}

{% block extra_scripts %}
{% if has_data %}
<script src="{% static 'vendor/gantt/frappe-gantt.umd.js' %}"></script>
<script>
  const tasks = {{ tasks_json }};
  const gantt = new Gantt('#gantt-here', tasks, {
    view_mode: 'Month',
    readonly: true,
    today_button: true,
    popup_on: 'hover',
    bar_height: 28,
    padding: 18,
    scroll_to: 'today',
  });
</script>
{% endif %}
{% endblock extra_scripts %}
```

- [ ] **Step 2: Run all timeline tests**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_entity_pipeline_timeline_views --settings pipes.settings.local -v 2
```

Expected: All tests PASS

- [ ] **Step 3: Run broader family tests to check no regressions**

```bash
docker compose exec app python manage.py test pipes.family.tests --settings pipes.settings.local -v 2 2>&1 | tail -20
```

Expected: All previously passing tests still pass (2 pre-existing failures in pipeline tests are unrelated — ignore them)

- [ ] **Step 4: Commit**

```bash
git add pipes/family/templates/project/project-timeline.html
git commit -m "feat: rewrite project-timeline.html with Frappe Gantt chart and milestones table"
```

---

## Self-Review

**Spec coverage:**
- ✅ RBAC min_level=1, 403 for unauthorized (Task 1)
- ✅ 3 queries, no N+1: project meta, run entities, model rels bulk (Task 1)
- ✅ Project bar with `gantt-bar-project`, project runs with `gantt-bar-run`, models with `gantt-bar-model` (Task 1)
- ✅ Model name formatted as `<run name> / <model name>` (Task 1)
- ✅ Entities missing dates skipped (Task 1)
- ✅ Milestones as separate list with `is_past`, sorted by date (Task 1)
- ✅ Context: `entity`, `family`, `kind`, `list_url`, `tasks_json`, `has_data`, `milestones` (Task 1)
- ✅ View mode buttons: Week, Month, Year (Task 2)
- ✅ Legend: blue/green/bright-blue with correct hex values (Task 2)
- ✅ Gantt options: `view_mode: 'Month'`, `readonly: true`, `today_button: true`, `popup_on: 'hover'`, `bar_height: 28`, `padding: 18`, `scroll_to: 'today'` (Task 2)
- ✅ Bar color CSS selectors `.gantt .bar-wrapper.gantt-bar-* .bar` (Task 2)
- ✅ Milestones table: Date, Name, Description; past rows at opacity 0.5 (Task 2)
- ✅ Empty state for chart and milestones (Task 2)
- ✅ Breadcrumb: MyProject › Projects › Project(<name>) › Timeline (Task 2)
- ✅ `{% block title %}Timeline — PIPES{% endblock %}` (Task 2)

**Placeholder scan:** None found.

**Type consistency:** `tasks_json` is `json.dumps(tasks)` in the view and `{{ tasks_json }}` in the template — consistent. `milestones` is a list of dicts with `name`, `date`, `description`, `is_past` — used consistently across view and template.
