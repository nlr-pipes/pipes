# Project Runs Section on Project Overview Page — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Project Runs card to the project overview page that always shows, listing all runs in a table (with model counts) or an empty state with a placeholder Add button.

**Architecture:** `ProjectOverviewView` queries project runs via `EntityRelationship` (label=`'runs'`) and model counts via a second bulk query (label=`'requires'`). The context list `project_runs` is passed to the template, which renders the card at the top of the right column.

**Tech Stack:** Django 5.x, Bootstrap 5, Font Awesome, Django template tags. Tests via `docker compose exec app python manage.py test --settings pipes.settings.local`.

---

## File Map

| Action | File |
|--------|------|
| Modify | `pipes/family/views/project/ProjectOverviewView.py` |
| Modify | `pipes/family/templates/project/project-overview.html` |
| Modify | `pipes/family/tests/test_project_overview_view.py` |

---

## Task 1: Update ProjectOverviewView to query project runs

**Files:**
- Modify: `pipes/family/views/project/ProjectOverviewView.py`
- Modify: `pipes/family/tests/test_project_overview_view.py`

- [ ] **Step 1: Write failing tests**

Add the following three test methods to the existing `ProjectOverviewViewTest` class in `pipes/family/tests/test_project_overview_view.py`.

First add the missing imports at the top of the file:

```python
from django.db.models import Count
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.family.models import Family
```

Then add these helper and test methods inside `ProjectOverviewViewTest`:

```python
def _make_run(self, name, scheduled_start='2024-02-01', scheduled_end='2024-06-30'):
    """Create a project_run Entity linked to self.entity via 'runs' relationship."""
    run = Entity.objects.create(
        family='default', kind='project_run', name=name, created_by=self.user
    )
    EntityVersion.objects.create(
        entity=run, version=1, is_current=True,
        metadata={
            'name': name,
            'description': f'Description of {name}',
            'scheduled_start': scheduled_start,
            'scheduled_end': scheduled_end,
        },
    )
    EntityRelationship.objects.create(
        source=self.entity, target=run, label='runs', created_by=self.user
    )
    return run

def _make_model(self, name, run_entity):
    """Create a model Entity linked to run_entity via 'requires' relationship."""
    model = Entity.objects.create(
        family='default', kind='model', name=name, created_by=self.user
    )
    EntityVersion.objects.create(
        entity=model, version=1, is_current=True,
        metadata={'name': name, 'description': '', 'type': 'Capacity Expansion',
                  'modeling_team': 'team1', 'scheduled_start': '2024-02-01',
                  'scheduled_end': '2024-05-31'},
    )
    EntityRelationship.objects.create(
        source=run_entity, target=model, label='requires', created_by=self.user
    )
    return model

def test_overview_no_runs_shows_empty_context(self):
    response = self.client.get(self.url)
    self.assertEqual(response.status_code, 200)
    self.assertEqual(response.context['project_runs'], [])

def test_overview_shows_project_runs_with_model_count(self):
    run = self._make_run('run_1')
    self._make_model('reeds', run)
    response = self.client.get(self.url)
    self.assertEqual(response.status_code, 200)
    self.assertEqual(len(response.context['project_runs']), 1)
    entry = response.context['project_runs'][0]
    self.assertEqual(entry['entity'].pk, run.pk)
    self.assertEqual(entry['model_count'], 1)
    self.assertEqual(entry['meta']['name'], 'run_1')
    self.assertContains(response, 'run_1')

def test_overview_model_count_per_run_is_correct(self):
    run_a = self._make_run('run_a')
    run_b = self._make_run('run_b')
    self._make_model('model_1', run_a)
    self._make_model('model_2', run_a)
    self._make_model('model_3', run_b)
    response = self.client.get(self.url)
    runs = {r['entity'].name: r['model_count'] for r in response.context['project_runs']}
    self.assertEqual(runs['run_a'], 2)
    self.assertEqual(runs['run_b'], 1)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test \
  pipes.family.tests.test_project_overview_view.ProjectOverviewViewTest.test_overview_no_runs_shows_empty_context \
  pipes.family.tests.test_project_overview_view.ProjectOverviewViewTest.test_overview_shows_project_runs_with_model_count \
  pipes.family.tests.test_project_overview_view.ProjectOverviewViewTest.test_overview_model_count_per_run_is_correct \
  --settings pipes.settings.local
```

Expected: `KeyError` on `project_runs` — the context key doesn't exist yet.

- [ ] **Step 3: Update ProjectOverviewView**

Replace the full contents of `pipes/family/views/project/ProjectOverviewView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Count
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import collaborators_context, user_has_role_on_object
from pipes.domain.models import Entity, EntityRelationship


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
        ctx['source_configs'] = entity.config_records.order_by('-created_at')
        ctx['source_diagrams'] = entity.diagrams.order_by('-created_at')

        # Project runs via 'runs' relationship
        run_entities = Entity.objects.filter(
            incoming_relationships__source=entity,
            incoming_relationships__label='runs',
        ).prefetch_related('versions').order_by('name')

        # Model counts per run — one bulk query
        model_count_map = {
            row['source_id']: row['n']
            for row in EntityRelationship.objects
            .filter(source__in=run_entities, label='requires')
            .values('source_id')
            .annotate(n=Count('id'))
        }

        ctx['project_runs'] = [
            {
                'entity': run,
                'meta': run.current_version.metadata if run.current_version else {},
                'model_count': model_count_map.get(run.pk, 0),
            }
            for run in run_entities
        ]

        return render(request, 'project/project-overview.html', ctx)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test \
  pipes.family.tests.test_project_overview_view \
  --settings pipes.settings.local
```

Expected: All tests pass including the 3 new ones.

- [ ] **Step 5: Commit**

```bash
git add pipes/family/views/project/ProjectOverviewView.py \
        pipes/family/tests/test_project_overview_view.py
git commit -m "feat(overview): query project runs and model counts for overview context"
```

---

## Task 2: Add Project Runs card to the overview template

**Files:**
- Modify: `pipes/family/templates/project/project-overview.html`

- [ ] **Step 1: Locate the right column insertion point**

Open `pipes/family/templates/project/project-overview.html`. Find the line that opens the right column and the Sources card:

```html
    <div class="col-lg-4">

      <!-- Sources -->
```

The Project Runs card goes immediately after `<div class="col-lg-4">` and before `<!-- Sources -->`.

- [ ] **Step 2: Insert the Project Runs card**

Add the following block between `<div class="col-lg-4">` and `<!-- Sources -->`:

```html
      <!-- Project Runs -->
      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header bg-transparent border-bottom">
          <h6 class="mb-0 fw-semibold">
            <i class="fa-solid fa-list-check me-2" style="color:#0079C2;"></i>Project Runs
          </h6>
          <p class="text-muted mb-0 mt-1" style="font-size:0.75rem;">
            {{ project_runs|length }} run{{ project_runs|length|pluralize }} in this project
          </p>
        </div>
        {% if project_runs %}
        <div class="table-responsive">
          <table class="table table-sm k-table mb-0" style="font-size:0.8rem;">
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
                <td class="fw-medium">{{ run.meta.name|default:run.entity.name }}</td>
                <td class="text-muted">{{ run.meta.description|default:"—"|truncatechars:60 }}</td>
                <td class="text-center">{{ run.model_count }}</td>
                <td>{{ run.meta.scheduled_start|slice:":10"|default:"—" }}</td>
                <td>{{ run.meta.scheduled_end|slice:":10"|default:"—" }}</td>
                <td>
                  <a href="#" class="btn btn-sm btn-outline-secondary" title="View project run">
                    <i class="fa-solid fa-arrow-up-right-from-square"></i>
                  </a>
                </td>
              </tr>
              {% endfor %}
            </tbody>
          </table>
        </div>
        {% else %}
        <div class="card-body small">
          <p class="text-muted mb-3">No project runs yet.</p>
          <a href="#" class="btn btn-sm btn-outline-secondary disabled">
            <i class="fa-solid fa-plus me-1"></i>Add Project Run
          </a>
        </div>
        {% endif %}
      </div>
```

- [ ] **Step 3: Add a template test for the empty state message**

Add this test method to `ProjectOverviewViewTest` in `pipes/family/tests/test_project_overview_view.py`:

```python
def test_overview_no_runs_shows_add_button(self):
    response = self.client.get(self.url)
    self.assertContains(response, 'No project runs yet.')
    self.assertContains(response, 'Add Project Run')

def test_overview_runs_table_shows_model_count(self):
    run = self._make_run('run_x')
    self._make_model('m1', run)
    self._make_model('m2', run)
    response = self.client.get(self.url)
    self.assertContains(response, 'run_x')
    # model count 2 appears in the table cell
    self.assertContains(response, '>2<')
```

- [ ] **Step 4: Run all overview tests**

```bash
docker compose exec app python manage.py test \
  pipes.family.tests.test_project_overview_view \
  --settings pipes.settings.local
```

Expected: All tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/family/templates/project/project-overview.html \
        pipes/family/tests/test_project_overview_view.py
git commit -m "feat(overview): add Project Runs card to project overview right column"
```

---

## Task 3: Full test suite verification

- [ ] **Step 1: Run the full test suite**

```bash
docker compose exec app python manage.py test --settings pipes.settings.local 2>&1 | grep "^ERROR\|^FAIL\|Ran [0-9]"
```

Expected: Only the 2 pre-existing `test_entity_pipeline_timeline_views` errors. All other tests pass.

- [ ] **Step 2: Commit if any fixes were needed**

```bash
git add -p
git commit -m "fix(overview): address test suite failures after project runs card"
```
