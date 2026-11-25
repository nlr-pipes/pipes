# Project Deletion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add project deletion with confirmation modal that lists all descendant entities by kind, deletes the project subgraph atomically using a recursive CTE, and writes a deletion note to source config records.

**Architecture:** `ProjectDeleteView` handles the POST using `downstream()` (existing recursive CTE) to collect all descendants, deletes relationships then entities in one atomic transaction. The confirmation modal data (descendants grouped by kind) is built in `ProjectOverviewView` using a bulk `FamilyKind` lookup. The `pre_delete` signal is extended to immediately write the deletion note when a `project` entity is deleted. The config record template shows the note as a dismissible banner.

**Tech Stack:** Django 5.x, PostgreSQL recursive CTE (`pipes/domain/utils.py:downstream`), Bootstrap 5 modal. Tests via `docker compose exec app python manage.py test --settings pipes.settings.local`.

---

## File Map

| Action | File |
|--------|------|
| Modify | `pipes/config/signals.py` |
| Modify | `pipes/family/views/project/ProjectOverviewView.py` |
| Create | `pipes/family/views/project/ProjectDeleteView.py` |
| Modify | `pipes/family/views/project/__init__.py` |
| Modify | `pipes/family/views/__init__.py` |
| Modify | `pipes/family/urls.py` |
| Modify | `pipes/family/templates/project/project-overview.html` |
| Modify | `pipes/config/templates/config-record-create.html` |
| Create | `pipes/family/tests/test_project_delete_view.py` |

---

## Task 1: Fix deletion signal for project-level deletes

**Files:**
- Modify: `pipes/config/signals.py`

The current `_write_deletion_note_on_configs` only writes the note when `entities.count() == 1` (last entity). When deleting a whole project subgraph, all entities are removed at once so the count is always > 1. We add a force variant that writes immediately, triggered when the deleted entity is a `project`.

- [ ] **Step 1: Write failing test**

Create `pipes/config/tests/test_signals.py` additions — add to the existing test file. Read it first:

```bash
cat pipes/config/tests/test_signals.py
```

Then add this test class at the bottom of `pipes/config/tests/test_signals.py`:

```python
class ProjectDeletionNoteSignalTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u', password='pass')
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )

    def _make_project_with_config(self):
        from pipes.domain.models import Entity, EntityVersion, EntityRelationship
        from pipes.config.models import ConfigRecord
        config = ConfigRecord.objects.create(
            name='cfg', data='', format='TOML',
            status=ConfigRecord.Status.SUBMITTED,
            created_by=self.user, updated_by=self.user,
        )
        project = Entity.objects.create(family='default', kind='project', name='proj', created_by=self.user)
        EntityVersion.objects.create(entity=project, version=1, is_current=True,
            metadata={'name': 'proj', 'owner': {'email': 'a@b.com', 'first_name': 'A', 'last_name': 'B'},
                      'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31'})
        run = Entity.objects.create(family='default', kind='project_run', name='run1', created_by=self.user)
        EntityVersion.objects.create(entity=run, version=1, is_current=True,
            metadata={'name': 'run1', 'scheduled_start': '2024-02-01', 'scheduled_end': '2024-06-30'})
        EntityRelationship.objects.create(source=project, target=run, label='runs', created_by=self.user)
        config.entities.add(project)
        config.entities.add(run)
        return config, project, run

    def test_project_delete_writes_note_immediately(self):
        config, project, run = self._make_project_with_config()
        self.assertIsNone(config.note)
        # Simulate project deletion (signal fires on project entity)
        project.delete()
        config.refresh_from_db()
        self.assertIsNotNone(config.note)
        self.assertIn('proj', config.note)

    def test_project_delete_note_contains_name_and_date(self):
        config, project, run = self._make_project_with_config()
        project.delete()
        config.refresh_from_db()
        self.assertIn('proj', config.note)
        self.assertIn(str(timezone.now().date()), config.note)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_signals.ProjectDeletionNoteSignalTest --settings pipes.settings.local
```

Expected: FAIL — `project.delete()` calls existing signal which uses last-entity count check; note is not written because 2 entities are still in M2M.

- [ ] **Step 3: Update signals.py**

Replace the full contents of `pipes/config/signals.py`:

```python
from django.contrib.contenttypes.models import ContentType
from django.db.models.deletion import ProtectedError
from django.db.models.signals import pre_delete, post_save
from django.dispatch import receiver
from django.utils import timezone

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.config.models import ConfigRecord


@receiver(post_save, sender=ConfigRecord)
def auto_create_admin_binding(sender, instance, created, **kwargs):
    if not created or not instance.created_by:
        return
    admin_role = AccessRole.objects.filter(name='Admin').first()
    if not admin_role:
        return
    ct = ContentType.objects.get_for_model(ConfigRecord)
    UserResourceBinding.objects.get_or_create(
        user=instance.created_by,
        content_type=ct,
        object_id=instance.pk,
        defaults={'role': admin_role},
    )


@receiver(pre_delete, sender=ConfigRecord)
def block_deletion_of_submitted_config(sender, instance, **kwargs):
    if instance.status != ConfigRecord.Status.SUBMITTED:
        return
    if instance.note is not None:
        return
    if instance.entities.exists():
        raise ProtectedError(
            f"Cannot delete ConfigRecord '{instance.name}': it is SUBMITTED and has associated entities.",
            {instance},
        )


def _write_deletion_note_on_configs(entity):
    """Write note when this is the last entity on a submitted config record."""
    note = f"All ingested entities deleted on {timezone.now().date()}"
    affected = entity.config_records.filter(status=ConfigRecord.Status.SUBMITTED, note__isnull=True)
    for config in affected:
        if config.entities.count() == 1:
            config.note = note
            config.save(update_fields=['note'])


def _write_deletion_note_on_configs_force(entity):
    """Write note immediately to all linked submitted config records (used for project deletion)."""
    note = f"Project '{entity.name}' and all related entities deleted on {timezone.now().date()}"
    entity.config_records.filter(
        status=ConfigRecord.Status.SUBMITTED
    ).update(note=note)


def handle_entity_pre_delete_for_configs(sender, instance, **kwargs):
    if instance.kind == 'project':
        _write_deletion_note_on_configs_force(instance)
    else:
        _write_deletion_note_on_configs(instance)


def _connect_entity_signal():
    from pipes.domain.models import Entity
    pre_delete.connect(
        handle_entity_pre_delete_for_configs,
        sender=Entity,
        dispatch_uid='configs.handle_entity_pre_delete_for_configs',
    )
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_signals --settings pipes.settings.local
```

Expected: All tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/config/signals.py pipes/config/tests/test_signals.py
git commit -m "fix(signals): write deletion note immediately when project entity is deleted"
```

---

## Task 2: Update ProjectOverviewView with descendants_by_kind context

**Files:**
- Modify: `pipes/family/views/project/ProjectOverviewView.py`

- [ ] **Step 1: Write failing test**

Add to `pipes/family/tests/test_project_overview_view.py`:

```python
def test_overview_admin_gets_descendants_by_kind(self):
    run = self._make_run('run_1')
    self._make_model('reeds', run)
    response = self.client.get(self.url)
    self.assertIn('descendants_by_kind', response.context)
    # 'Project Runs' key should be present with 1 entry
    dby_kind = response.context['descendants_by_kind']
    self.assertIn('Project Runs', dby_kind)
    self.assertEqual(len(dby_kind['Project Runs']), 1)
    self.assertEqual(dby_kind['Project Runs'][0]['name'], 'run_1')

def test_overview_viewer_has_no_descendants_by_kind(self):
    viewer = User.objects.create_user(username='viewer2', password='pass')
    ct = ContentType.objects.get_for_model(Entity)
    from pipes.access.models import AccessRole, UserResourceBinding
    viewer_role, _ = AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
    UserResourceBinding.objects.create(
        user=viewer, content_type=ct, object_id=self.entity.pk, role=viewer_role
    )
    self.client.force_login(viewer)
    response = self.client.get(self.url)
    self.assertNotIn('descendants_by_kind', response.context)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_overview_view.ProjectOverviewViewTest.test_overview_admin_gets_descendants_by_kind pipes.family.tests.test_project_overview_view.ProjectOverviewViewTest.test_overview_viewer_has_no_descendants_by_kind --settings pipes.settings.local
```

Expected: FAIL — `descendants_by_kind` not in context.

- [ ] **Step 3: Update ProjectOverviewView**

Replace the full contents of `pipes/family/views/project/ProjectOverviewView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import collaborators_context, user_has_role_on_object
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.domain.utils import downstream
from pipes.family.models import FamilyKind


class ProjectOverviewView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=1):
            raise PermissionDenied

        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, entity, min_level=4)

        ctx = {'entity': entity, 'is_admin': is_admin}
        ctx.update(collaborators_context(request, entity,
            add_url_name='entity_access_group_add',
            revoke_url_name='entity_access_group_revoke',
        ))
        ctx['kind'] = entity.kind
        ctx['family'] = entity.family
        ctx['list_url'] = reverse('project_list')
        ctx['source_configs'] = entity.config_records.order_by('-created_at')
        ctx['source_diagrams'] = entity.diagrams.order_by('-created_at')

        # Project runs via 'runs' relationship — prefetch current versions without N+1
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
                'meta': run.current_versions[0].metadata if run.current_versions else {},
                'model_count': model_count_map.get(run.pk, 0),
            }
            for run in run_entities
        ]

        # Descendants by kind — for delete confirmation modal (admins only)
        if is_admin:
            family_kinds = {
                (fk.family, fk.kind): fk.label_plural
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

- [ ] **Step 4: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_overview_view --settings pipes.settings.local
```

Expected: All 13 tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/family/views/project/ProjectOverviewView.py pipes/family/tests/test_project_overview_view.py
git commit -m "feat(overview): add descendants_by_kind context for delete confirmation modal"
```

---

## Task 3: Create ProjectDeleteView

**Files:**
- Create: `pipes/family/views/project/ProjectDeleteView.py`
- Create: `pipes/family/tests/test_project_delete_view.py`

- [ ] **Step 1: Write failing tests**

Create `pipes/family/tests/test_project_delete_view.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.family.models import Family


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_binding(user, entity, role):
    ct = ContentType.objects.get_for_model(Entity)
    UserResourceBinding.objects.create(
        user=user, content_type=ct, object_id=entity.pk, role=role
    )


class ProjectDeleteViewTest(TestCase):

    def setUp(self):
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.admin_role = make_role('Admin', 4)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='admin', password='pass')

        # Create project entity
        self.project = Entity.objects.create(
            family='default', kind='project', name='myproj', created_by=self.user
        )
        EntityVersion.objects.create(
            entity=self.project, version=1, is_current=True,
            metadata={
                'name': 'myproj',
                'owner': {'email': 'a@b.com', 'first_name': 'A', 'last_name': 'B'},
                'scheduled_start': '2024-01-01',
                'scheduled_end': '2024-12-31',
            },
        )
        make_binding(self.user, self.project, self.admin_role)

        # Create run entity linked to project
        self.run = Entity.objects.create(
            family='default', kind='project_run', name='run_1', created_by=self.user
        )
        EntityVersion.objects.create(
            entity=self.run, version=1, is_current=True,
            metadata={'name': 'run_1', 'scheduled_start': '2024-02-01', 'scheduled_end': '2024-06-30'},
        )
        EntityRelationship.objects.create(
            source=self.project, target=self.run, label='runs', created_by=self.user
        )

        # Create model linked to run
        self.model = Entity.objects.create(
            family='default', kind='model', name='reeds', created_by=self.user
        )
        EntityVersion.objects.create(
            entity=self.model, version=1, is_current=True,
            metadata={'name': 'reeds', 'type': 'Capacity Expansion', 'description': 'ReEDS',
                      'modeling_team': 'team1', 'scheduled_start': '2024-02-01', 'scheduled_end': '2024-05-31'},
        )
        EntityRelationship.objects.create(
            source=self.run, target=self.model, label='requires', created_by=self.user
        )

        self.url = reverse('project_delete', kwargs={'pk': self.project.pk})
        self.client.force_login(self.user)

    def test_delete_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 302)

    def test_delete_viewer_gets_403(self):
        viewer = User.objects.create_user(username='viewer', password='pass')
        make_binding(viewer, self.project, self.viewer_role)
        self.client.force_login(viewer)
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 403)

    def test_delete_removes_project(self):
        self.client.post(self.url)
        self.assertFalse(Entity.objects.filter(pk=self.project.pk).exists())

    def test_delete_removes_descendants(self):
        self.client.post(self.url)
        self.assertFalse(Entity.objects.filter(pk=self.run.pk).exists())
        self.assertFalse(Entity.objects.filter(pk=self.model.pk).exists())

    def test_delete_removes_all_relationships(self):
        self.client.post(self.url)
        self.assertEqual(
            EntityRelationship.objects.filter(
                source_id__in=[self.project.pk, self.run.pk, self.model.pk]
            ).count(),
            0,
        )

    def test_delete_redirects_to_project_list(self):
        response = self.client.post(self.url)
        self.assertRedirects(response, reverse('project_list'))

    def test_delete_writes_note_to_config_record(self):
        config = ConfigRecord.objects.create(
            name='cfg', data='', format='TOML',
            status=ConfigRecord.Status.SUBMITTED,
            created_by=self.user, updated_by=self.user,
        )
        config.entities.add(self.project)
        config.entities.add(self.run)
        self.client.post(self.url)
        config.refresh_from_db()
        self.assertIsNotNone(config.note)
        self.assertIn('myproj', config.note)

    def test_overview_shows_delete_button_for_admin(self):
        overview_url = reverse('project_overview', kwargs={'pk': self.project.pk})
        response = self.client.get(overview_url)
        self.assertContains(response, 'Delete Project')

    def test_overview_hides_delete_button_for_viewer(self):
        viewer = User.objects.create_user(username='viewer2', password='pass')
        make_binding(viewer, self.project, self.viewer_role)
        self.client.force_login(viewer)
        overview_url = reverse('project_overview', kwargs={'pk': self.project.pk})
        response = self.client.get(overview_url)
        self.assertNotContains(response, 'Delete Project')
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_delete_view --settings pipes.settings.local
```

Expected: `NoReverseMatch` for `project_delete` — view doesn't exist yet.

- [ ] **Step 3: Create ProjectDeleteView.py**

Create `pipes/family/views/project/ProjectDeleteView.py`:

```python
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity, EntityRelationship
from pipes.domain.utils import downstream


class ProjectDeleteView(LoginRequiredMixin, View):

    def post(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=4):
            raise PermissionDenied

        name = entity.name

        with transaction.atomic():
            descendants = downstream(entity)
            all_entity_ids = list(descendants.values_list('pk', flat=True)) + [entity.pk]

            # Delete all relationships first (PROTECT constraint)
            EntityRelationship.objects.filter(
                Q(source_id__in=all_entity_ids) | Q(target_id__in=all_entity_ids)
            ).delete()

            # Delete children first, then root — pre_delete signal on project writes note
            descendants.delete()
            entity.delete()

        messages.success(request, f'Project "{name}" and all related entities have been deleted.')
        return redirect(reverse('project_list'))
```

- [ ] **Step 4: Wire up exports and URL**

Update `pipes/family/views/project/__init__.py` — add `ProjectDeleteView`:

```python
from .ProjectDeleteView import ProjectDeleteView
from .ProjectListView import ProjectListView
from .ProjectMilestoneListView import ProjectMilestoneListView
from .ProjectOverviewView import ProjectOverviewView
from .ProjectPipelineView import ProjectPipelineView
from .ProjectTimelineView import ProjectTimelineView
```

Update `pipes/family/views/__init__.py`:

```python
from .project import (
    ProjectDeleteView,
    ProjectListView,
    ProjectMilestoneListView,
    ProjectOverviewView,
    ProjectPipelineView,
    ProjectTimelineView,
)
```

Update `pipes/family/urls.py`:

```python
from django.urls import path

from pipes.family.views import (
    ProjectDeleteView,
    ProjectListView,
    ProjectOverviewView,
    ProjectPipelineView,
    ProjectTimelineView,
    ProjectMilestoneListView,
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
    path("project/<int:pk>/delete/",
         ProjectDeleteView.as_view(), name="project_delete"),
]
```

- [ ] **Step 5: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_delete_view --settings pipes.settings.local
```

Expected: 7 tests pass (the 2 template tests for delete button will fail until Task 4).

- [ ] **Step 6: Commit**

```bash
git add pipes/family/views/project/ProjectDeleteView.py \
        pipes/family/views/project/__init__.py \
        pipes/family/views/__init__.py \
        pipes/family/urls.py \
        pipes/family/tests/test_project_delete_view.py
git commit -m "feat(family): add ProjectDeleteView with cascading subgraph deletion"
```

---

## Task 4: Add delete button and confirmation modal to project-overview.html

**Files:**
- Modify: `pipes/family/templates/project/project-overview.html`

- [ ] **Step 1: Add Delete Project button to page header**

In `pipes/family/templates/project/project-overview.html`, find the page header `<div class="mb-4">` block (contains the entity name `h4`). Add the delete button after the status badges, just before closing the `h4`:

The current `h4` ends with the `is_public` badge block. Add the button immediately after `</h4>`:

```html
    {% if is_admin %}
    <div class="mt-2">
      <button type="button" class="btn btn-outline-danger btn-sm"
              data-bs-toggle="modal" data-bs-target="#deleteProjectModal">
        <i class="fa-solid fa-trash me-1"></i>Delete Project
      </button>
    </div>
    {% endif %}
```

This goes between `</h4>` and `{% if entity.current_version.metadata.title %}`.

- [ ] **Step 2: Add delete confirmation modal**

At the very end of the `{% block content %}` block, just before `{% endblock content %}`, add:

```html
  {% if is_admin %}
  <div class="modal fade" id="deleteProjectModal" tabindex="-1" aria-labelledby="deleteProjectModalLabel" aria-hidden="true">
    <div class="modal-dialog modal-dialog-scrollable modal-lg">
      <div class="modal-content">
        <div class="modal-header">
          <h6 class="modal-title fw-semibold" id="deleteProjectModalLabel">
            <i class="fa-solid fa-triangle-exclamation me-2 text-danger"></i>Delete Project
          </h6>
          <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
        </div>
        <div class="modal-body small">
          <p>Are you sure you want to delete <strong>{{ entity.current_version.metadata.name|default:entity.name }}</strong>? This action cannot be undone.</p>
          {% if descendants_by_kind %}
          <p class="mb-2 fw-semibold">The following entities will also be permanently deleted:</p>
          {% for label, items in descendants_by_kind.items %}
          <p class="mb-1 fw-semibold">{{ label }} ({{ items|length }})</p>
          <div class="table-responsive mb-3">
            <table class="table table-sm k-table mb-0" style="font-size:0.8rem;">
              <thead>
                <tr>
                  <th scope="col">Name</th>
                  <th scope="col">Family</th>
                  <th scope="col">Description</th>
                </tr>
              </thead>
              <tbody>
                {% for item in items %}
                <tr>
                  <td class="fw-medium">{{ item.name }}</td>
                  <td class="text-muted">{{ item.family }}</td>
                  <td class="text-muted">{{ item.description|default:"—" }}</td>
                </tr>
                {% endfor %}
              </tbody>
            </table>
          </div>
          {% endfor %}
          {% endif %}
        </div>
        <div class="modal-footer">
          <button type="button" class="btn btn-outline-secondary btn-sm" data-bs-dismiss="modal">Cancel</button>
          <form method="post" action="{% url 'project_delete' entity.pk %}">
            {% csrf_token %}
            <button type="submit" class="btn btn-danger btn-sm">
              <i class="fa-solid fa-trash me-1"></i>Delete Project
            </button>
          </form>
        </div>
      </div>
    </div>
  </div>
  {% endif %}
```

- [ ] **Step 3: Run all delete view tests**

```bash
docker compose exec app python manage.py test pipes.family.tests.test_project_delete_view --settings pipes.settings.local
```

Expected: All 9 tests pass.

- [ ] **Step 4: Commit**

```bash
git add pipes/family/templates/project/project-overview.html
git commit -m "feat(overview): add Delete Project button and confirmation modal with descendants table"
```

---

## Task 5: Show deletion note in config record template

**Files:**
- Modify: `pipes/config/templates/config-record-create.html`

- [ ] **Step 1: Add note banner**

In `pipes/config/templates/config-record-create.html`, find the line:

```html
  {% if errors %}
```

Insert the following block immediately **before** `{% if errors %}`:

```html
  {% if record and record.note %}
  <div class="alert alert-warning alert-dismissible fade show d-flex align-items-start gap-2 mb-4" role="alert">
    <i class="fa-solid fa-triangle-exclamation mt-1 flex-shrink-0" style="color:#EE9521;"></i>
    <div>
      <strong>Project deleted:</strong> {{ record.note }}
    </div>
    <button type="button" class="btn-close ms-auto" data-bs-dismiss="alert" aria-label="Close"></button>
  </div>
  {% endif %}
```

- [ ] **Step 2: Write a test for the note banner**

Add to `pipes/config/tests/test_validate_api.py` — actually add a new test file `pipes/config/tests/test_config_record_create_view.py`:

```python
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from pipes.config.models import ConfigRecord
from pipes.family.models import Family


class ConfigRecordNoteDisplayTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u', password='pass')
        self.client.force_login(self.user)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )

    def test_note_banner_shown_when_note_set(self):
        config = ConfigRecord.objects.create(
            name='cfg', data='', format='TOML',
            status=ConfigRecord.Status.SUBMITTED,
            note="Project 'myproj' and all related entities deleted on 2026-06-11",
            created_by=self.user, updated_by=self.user,
        )
        url = reverse('myproject_config_record_create') + f'?id={config.pk}'
        response = self.client.get(url)
        self.assertContains(response, 'Project deleted:')
        self.assertContains(response, 'myproj')

    def test_note_banner_hidden_when_no_note(self):
        config = ConfigRecord.objects.create(
            name='cfg2', data='', format='TOML',
            status=ConfigRecord.Status.SUBMITTED,
            created_by=self.user, updated_by=self.user,
        )
        url = reverse('myproject_config_record_create') + f'?id={config.pk}'
        response = self.client.get(url)
        self.assertNotContains(response, 'Project deleted:')
```

- [ ] **Step 3: Run tests**

```bash
docker compose exec app python manage.py test pipes.config.tests.test_config_record_create_view --settings pipes.settings.local
```

Expected: All 2 tests pass.

- [ ] **Step 4: Commit**

```bash
git add pipes/config/templates/config-record-create.html \
        pipes/config/tests/test_config_record_create_view.py
git commit -m "feat(config): show deletion note banner on config record page when project deleted"
```

---

## Task 6: Full test suite

- [ ] **Step 1: Run full suite**

```bash
docker compose exec app python manage.py test --settings pipes.settings.local 2>&1 | grep "^ERROR\|^FAIL\|Ran [0-9]"
```

Expected: Only the 2 pre-existing `test_entity_pipeline_timeline_views` errors. All other tests pass.

- [ ] **Step 2: Commit any fixes needed**

```bash
git add -p
git commit -m "fix: address full test suite regressions after project delete feature"
```
