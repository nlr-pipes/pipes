# Project Listing and Ingestion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the project listing page at `/workspace/projects/` and extend `ConfigSubmitAPI` to auto-bind the submitting user as Admin and propagate `GroupResourceBinding`s from the `ConfigRecord` to the new `Project`.

**Architecture:** The listing view uses Django's `ListView` + `Paginator`, filters projects via RBAC (direct `UserResourceBinding` + group-based `GroupResourceBinding`), annotates each project with a distinct collaborator count via a `Subquery`, and renders a Bootstrap table. The `ConfigSubmitAPI` is extended inside its existing `transaction.atomic()` block with two additional writes: a `UserResourceBinding` for the submitter and copies of the config's `GroupResourceBinding`s onto the project.

**Tech Stack:** Django 4.x, Django ORM (`Subquery`, `OuterRef`, `Count`), Bootstrap 5, Django `Paginator`, Django `TestCase` / DRF `APITestCase`.

---

## File Map

| Action | Path | Responsibility |
|--------|------|----------------|
| Modify | `pipes/configloader/apis/ConfigSubmitAPI.py` | Add Admin URB + group binding propagation after project creation |
| Modify | `pipes/project/views/ProjectListView.py` | RBAC filter, collaborator annotation, search, pagination |
| Modify | `pipes/project/templates/project-list.html` | Full listing UI |
| Modify | `pipes/project/urls.py` | URL already registered at `workspace/projects/` — no change needed |
| Create | `pipes/configloader/tests/test_submit_api_bindings.py` | Tests for Admin URB + group propagation |
| Modify | `pipes/project/tests/test_project_list_view.py` | Tests for listing view (RBAC, search, pagination, collaborator count) |

> Note: `pipes/project/urls.py` already registers `workspace/projects/` → `ProjectListView` with name `project_list`. No URL changes needed.

---

## Task 1: Extend `ConfigSubmitAPI` — grant Admin to submitter

**Files:**
- Modify: `pipes/configloader/apis/ConfigSubmitAPI.py`
- Create: `pipes/configloader/tests/test_submit_api_bindings.py`

- [ ] **Step 1: Write the failing test**

Create `pipes/configloader/tests/test_submit_api_bindings.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from rest_framework import status
from rest_framework.test import APITestCase

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.project.models import Project

VALID_TOML = """
type = "project"

[project]
name = "bindtest"
title = "Binding Test Project"
scheduled_start = "2024-01-01"
scheduled_end = "2024-12-31"

[project.owner]
first_name = "Jane"
last_name = "Doe"
email = "jane@example.com"
username = "jdoe"
"""


class ConfigSubmitAdminBindingTest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='submitter', password='pass123!!')
        self.admin_role = AccessRole.objects.create(name='Admin', level=4)
        self.client.force_authenticate(user=self.user)

    def test_submit_creates_admin_urb_for_submitter_on_project(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': VALID_TOML, 'format': 'TOML', 'name': 'Bind Test Config'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        project = Project.objects.get(metadata__name='bindtest')
        ct_project = ContentType.objects.get_for_model(Project)
        self.assertTrue(
            UserResourceBinding.objects.filter(
                user=self.user,
                content_type=ct_project,
                object_id=project.pk,
                role=self.admin_role,
            ).exists()
        )
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.configloader.tests.test_submit_api_bindings.ConfigSubmitAdminBindingTest.test_submit_creates_admin_urb_for_submitter_on_project --settings pipes.settings.local
```

Expected: FAIL — `AssertionError: False is not true` (no URB created yet).

- [ ] **Step 3: Implement Admin URB creation in `ConfigSubmitAPI`**

Edit `pipes/configloader/apis/ConfigSubmitAPI.py`. Add imports at the top:

```python
from pipes.access.models import AccessRole, GroupResourceBinding, UserResourceBinding
```

Inside the `with transaction.atomic():` block, after the `IntakeRecord.objects.create(...)` call and before `return Response(...)`, add:

```python
                admin_role = AccessRole.objects.get(name='Admin')
                ct_project = ContentType.objects.get_for_model(Project)
                UserResourceBinding.objects.create(
                    user=request.user,
                    content_type=ct_project,
                    object_id=project.pk,
                    role=admin_role,
                )
```

> `ContentType.objects.get_for_model(Project)` is already called earlier in the block — reuse that variable rather than calling it twice.

The final `with transaction.atomic():` block should look like:

```python
        try:
            with transaction.atomic():
                config_record = ConfigRecord.objects.create(
                    name=name,
                    data=content,
                    format=fmt,
                    status=ConfigRecord.Status.SUBMITTED,
                    created_by=request.user,
                    updated_by=request.user,
                )

                if validator.is_catalog:
                    return Response(
                        {'errors': ['Catalog intake is not yet implemented.']},
                        status=status.HTTP_501_NOT_IMPLEMENTED,
                    )

                project = Project.objects.create(
                    metadata=validator.project.model_dump(mode='json'),
                    created_by=request.user,
                    updated_by=request.user,
                )

                ct_config = ContentType.objects.get_for_model(ConfigRecord)
                ct_project = ContentType.objects.get_for_model(Project)
                IntakeRecord.objects.create(
                    source_content_type=ct_config,
                    source_object_id=config_record.pk,
                    target_content_type=ct_project,
                    target_object_id=project.pk,
                    created_by=request.user,
                )

                admin_role = AccessRole.objects.get(name='Admin')
                UserResourceBinding.objects.create(
                    user=request.user,
                    content_type=ct_project,
                    object_id=project.pk,
                    role=admin_role,
                )

                return Response({'id': config_record.pk, 'project_id': project.pk}, status=status.HTTP_201_CREATED)

        except Exception:
            return Response(
                {'errors': ['An unexpected error occurred. Please try again.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
docker compose exec app python manage.py test pipes.configloader.tests.test_submit_api_bindings.ConfigSubmitAdminBindingTest.test_submit_creates_admin_urb_for_submitter_on_project --settings pipes.settings.local
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add pipes/configloader/apis/ConfigSubmitAPI.py pipes/configloader/tests/test_submit_api_bindings.py
git commit -m "feat(configloader): grant submitter Admin URB on project after config submit"
```

---

## Task 2: Extend `ConfigSubmitAPI` — propagate group bindings to project

**Files:**
- Modify: `pipes/configloader/apis/ConfigSubmitAPI.py`
- Modify: `pipes/configloader/tests/test_submit_api_bindings.py`

- [ ] **Step 1: Write the failing test**

Add to `pipes/configloader/tests/test_submit_api_bindings.py`:

```python
from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding
from pipes.configloader.models import ConfigRecord
from django.contrib.contenttypes.models import ContentType


class ConfigSubmitGroupPropagationTest(APITestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='submitter2', password='pass123!!')
        self.admin_role = AccessRole.objects.create(name='Admin', level=4)
        self.viewer_role = AccessRole.objects.create(name='Viewer', level=1)
        self.client.force_authenticate(user=self.user)

        # Create a config record with a group binding
        self.config = ConfigRecord.objects.create(
            name='cfg-with-group',
            format='TOML',
            status='DRAFT',
            created_by=self.user,
        )
        self.group = AccessGroup.objects.create(name='Team Alpha')
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        GroupResourceBinding.objects.create(
            group=self.group,
            content_type=ct_config,
            object_id=self.config.pk,
        )

    def test_submit_propagates_config_group_bindings_to_project(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': VALID_TOML, 'format': 'TOML', 'name': 'cfg-with-group'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        project = Project.objects.get(metadata__name='bindtest')
        ct_project = ContentType.objects.get_for_model(Project)
        self.assertTrue(
            GroupResourceBinding.objects.filter(
                group=self.group,
                content_type=ct_project,
                object_id=project.pk,
            ).exists()
        )

    def test_submit_with_no_group_bindings_creates_no_group_bindings_on_project(self):
        response = self.client.post(
            '/api/config/submit/',
            data={'content': VALID_TOML, 'format': 'TOML', 'name': 'no-groups'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        project = Project.objects.get(metadata__name='bindtest')
        ct_project = ContentType.objects.get_for_model(Project)
        self.assertFalse(
            GroupResourceBinding.objects.filter(
                content_type=ct_project,
                object_id=project.pk,
            ).exists()
        )
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.configloader.tests.test_submit_api_bindings.ConfigSubmitGroupPropagationTest --settings pipes.settings.local
```

Expected: FAIL — `AssertionError: False is not true` (no group bindings propagated).

- [ ] **Step 3: Implement group binding propagation in `ConfigSubmitAPI`**

In `pipes/configloader/apis/ConfigSubmitAPI.py`, inside `transaction.atomic()`, after the `UserResourceBinding.objects.create(...)` call and before `return Response(...)`, add:

```python
                config_group_bindings = GroupResourceBinding.objects.filter(
                    content_type=ct_config,
                    object_id=config_record.pk,
                )
                GroupResourceBinding.objects.bulk_create([
                    GroupResourceBinding(
                        group=b.group,
                        content_type=ct_project,
                        object_id=project.pk,
                    )
                    for b in config_group_bindings
                ])
```

> `ct_config` is already assigned earlier in the block from the `IntakeRecord` creation — reuse it directly.

- [ ] **Step 4: Run the tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.configloader.tests.test_submit_api_bindings --settings pipes.settings.local
```

Expected: all tests PASS.

- [ ] **Step 5: Commit**

```bash
git add pipes/configloader/apis/ConfigSubmitAPI.py pipes/configloader/tests/test_submit_api_bindings.py
git commit -m "feat(configloader): propagate ConfigRecord group bindings to Project on submit"
```

---

## Task 3: Project listing view — RBAC filter + collaborator annotation

**Files:**
- Modify: `pipes/project/views/ProjectListView.py`
- Create: `pipes/project/tests/test_project_list_view.py`

- [ ] **Step 1: Write the failing tests**

Create `pipes/project/tests/test_project_list_view.py`:

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.project.models import Project


def make_project(name, created_by):
    return Project.objects.create(
        metadata={
            'name': name,
            'title': name,
            'owner': {'first_name': 'Alice', 'last_name': 'Smith', 'email': 'a@b.com'},
            'scheduled_start': '2024-01-01',
            'scheduled_end': '2024-12-31',
        },
        created_by=created_by,
    )


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectListRBACTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.other = User.objects.create_user(username='u2', password='pass')
        self.url = reverse('project_list')

    def test_unauthenticated_redirects_to_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/account/login', response['Location'])

    def test_user_sees_only_projects_they_have_direct_binding_on(self):
        p_mine = make_project('mine', self.user)
        p_other = make_project('other', self.other)
        ct = ContentType.objects.get_for_model(Project)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=p_mine.pk, role=self.admin_role
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        pks = [p.pk for p in response.context['projects']]
        self.assertIn(p_mine.pk, pks)
        self.assertNotIn(p_other.pk, pks)

    def test_user_sees_project_via_group_binding(self):
        project = make_project('shared', self.other)
        group = AccessGroup.objects.create(name='Team')
        GroupMembership.objects.create(user=self.user, group=group, role=self.viewer_role)
        ct = ContentType.objects.get_for_model(Project)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=project.pk)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [p.pk for p in response.context['projects']]
        self.assertIn(project.pk, pks)

    def test_superuser_sees_all_projects(self):
        make_project('p1', self.user)
        make_project('p2', self.other)
        super_user = User.objects.create_superuser(username='admin', password='pass', email='a@a.com')
        self.client.force_login(super_user)
        response = self.client.get(self.url)
        self.assertEqual(response.context['projects'].count(), 2)


class ProjectListCollaboratorCountTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='owner', password='pass')
        ct = ContentType.objects.get_for_model(Project)
        self.project = make_project('collab-test', self.user)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.admin_role
        )
        self.url = reverse('project_list')
        self.client.force_login(self.user)

    def test_collaborator_count_is_zero_when_no_groups_bound(self):
        response = self.client.get(self.url)
        project = response.context['projects'].get(pk=self.project.pk)
        self.assertEqual(project.collaborator_count, 0)

    def test_collaborator_count_reflects_distinct_members_across_groups(self):
        u2 = User.objects.create_user(username='u2', password='pass')
        u3 = User.objects.create_user(username='u3', password='pass')
        g1 = AccessGroup.objects.create(name='G1')
        g2 = AccessGroup.objects.create(name='G2')
        GroupMembership.objects.create(user=u2, group=g1, role=self.viewer_role)
        GroupMembership.objects.create(user=u3, group=g1, role=self.viewer_role)
        # u2 is also in g2 — should still count as 1
        GroupMembership.objects.create(user=u2, group=g2, role=self.viewer_role)
        ct = ContentType.objects.get_for_model(Project)
        GroupResourceBinding.objects.create(group=g1, content_type=ct, object_id=self.project.pk)
        GroupResourceBinding.objects.create(group=g2, content_type=ct, object_id=self.project.pk)
        response = self.client.get(self.url)
        project = response.context['projects'].get(pk=self.project.pk)
        # u2 + u3 = 2 distinct users
        self.assertEqual(project.collaborator_count, 2)
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.project.tests.test_project_list_view --settings pipes.settings.local
```

Expected: FAIL — `AttributeError` (view returns `[]`) or import errors.

- [ ] **Step 3: Implement the view**

Replace the contents of `pipes/project/views/ProjectListView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Count, IntegerField, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.views.generic import ListView

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.project.models import Project


class ProjectListView(LoginRequiredMixin, ListView):
    model = Project
    template_name = 'project-list.html'
    context_object_name = 'projects'
    paginate_by = 50

    def get_queryset(self):
        user = self.request.user
        qs = self._accessible_projects(user)

        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(metadata__name__icontains=q)

        ct_project = ContentType.objects.get_for_model(Project)
        return qs.annotate(
            collaborator_count=Coalesce(
                Subquery(
                    GroupMembership.objects
                    .filter(
                        group__resource_bindings__content_type=ct_project,
                        group__resource_bindings__object_id=OuterRef('pk'),
                    )
                    .order_by()
                    .values('user_id')
                    .distinct()
                    .annotate(c=Count('user_id'))
                    .values('c'),
                    output_field=IntegerField(),
                ),
                Value(0),
                output_field=IntegerField(),
            )
        )

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['q'] = self.request.GET.get('q', '')
        return ctx

    def _accessible_projects(self, user):
        if user.is_superuser:
            return Project.objects.all()

        ct_project = ContentType.objects.get_for_model(Project)

        direct_ids = UserResourceBinding.objects.filter(
            user=user,
            content_type=ct_project,
        ).values_list('object_id', flat=True)

        group_ids = GroupResourceBinding.objects.filter(
            content_type=ct_project,
            group__memberships__user=user,
        ).values_list('object_id', flat=True)

        return Project.objects.filter(
            Q(pk__in=direct_ids) | Q(pk__in=group_ids)
        ).distinct()
```

> The collaborator `Subquery` annotation uses a correlated subquery on `GroupMembership` filtered through `GroupResourceBinding` for the current project's `pk`. `Coalesce(..., Value(0))` ensures projects with no groups show `0` rather than `None`.

- [ ] **Step 4: Run the tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.project.tests.test_project_list_view --settings pipes.settings.local
```

Expected: all tests PASS.

- [ ] **Step 5: Commit**

```bash
git add pipes/project/views/ProjectListView.py pipes/project/tests/test_project_list_view.py
git commit -m "feat(project): implement RBAC-filtered project list view with collaborator annotation"
```

---

## Task 4: Project listing template

**Files:**
- Modify: `pipes/project/templates/project-list.html`

> No new tests for pure template rendering — the view tests above verify the data; visual correctness is checked by running the dev server.

- [ ] **Step 1: Replace the template**

Replace the contents of `pipes/project/templates/project-list.html`:

```html
{% extends "base.html" %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'workspace' %}">Workspace</a></li>
      <li class="breadcrumb-item active" aria-current="page">Projects</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "workspace-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  {# Header row #}
  <div class="d-flex justify-content-between align-items-center mb-4">
    <div>
      <h4 class="mb-1 fw-semibold">Projects</h4>
      <p class="text-muted small mb-0">All projects you have access to.</p>
    </div>
    <div class="d-flex gap-2">
      <a href="{% url 'config_record_create' %}" class="btn" style="background-color:#0079C2;color:#fff;">
        <i class="fa-solid fa-file-code me-1"></i>Create via Config
      </a>
      <a href="{% url 'diagram_record_create' %}" class="btn btn-outline-secondary">
        <i class="fa-solid fa-diagram-project me-1"></i>Create via Diagram
      </a>
    </div>
  </div>

  {# Search box #}
  <form method="get" class="mb-3">
    <div class="input-group" style="max-width:400px;">
      <input type="text" name="q" class="form-control" placeholder="Search projects…" value="{{ q }}">
      <button class="btn btn-outline-secondary" type="submit">
        <i class="fa-solid fa-magnifying-glass"></i>
      </button>
      {% if q %}
        <a href="{% url 'project_list' %}" class="btn btn-outline-secondary">Clear</a>
      {% endif %}
    </div>
  </form>

  {# Table #}
  <div class="card border-0">
    {% if projects %}
    <div class="table-responsive">
      <table class="table table-hover mb-0">
        <thead class="table-light">
          <tr>
            <th scope="col" class="ps-4">Project Name</th>
            <th scope="col">Owner</th>
            <th scope="col">Created</th>
            <th scope="col">Collaborators</th>
          </tr>
        </thead>
        <tbody>
          {% for project in projects %}
          <tr>
            <td class="ps-4 fw-medium">
              <a href="{% url 'project_overview' %}?project_id={{ project.pk }}">{{ project.metadata.name }}</a>
            </td>
            <td class="text-muted small">
              {{ project.metadata.owner.first_name }} {{ project.metadata.owner.last_name }}
            </td>
            <td class="text-muted small">{{ project.created_at|date:"Y-m-d" }}</td>
            <td class="small">
              {% if project.collaborator_count %}
                <span class="badge bg-light text-dark border">{{ project.collaborator_count }}</span>
              {% else %}
                <span class="text-muted">—</span>
              {% endif %}
            </td>
          </tr>
          {% endfor %}
        </tbody>
      </table>
    </div>

    {# Pagination #}
    {% if is_paginated %}
    <div class="d-flex justify-content-center mt-3">
      <nav aria-label="Project list pagination">
        <ul class="pagination pagination-sm mb-0">
          {% if page_obj.has_previous %}
            <li class="page-item">
              <a class="page-link" href="?{% if q %}q={{ q }}&{% endif %}page={{ page_obj.previous_page_number }}">
                <i class="fa-solid fa-chevron-left"></i>
              </a>
            </li>
          {% endif %}
          {% for num in page_obj.paginator.page_range %}
            {% if page_obj.number == num %}
              <li class="page-item active"><span class="page-link">{{ num }}</span></li>
            {% elif num > page_obj.number|add:"-3" and num < page_obj.number|add:"3" %}
              <li class="page-item">
                <a class="page-link" href="?{% if q %}q={{ q }}&{% endif %}page={{ num }}">{{ num }}</a>
              </li>
            {% endif %}
          {% endfor %}
          {% if page_obj.has_next %}
            <li class="page-item">
              <a class="page-link" href="?{% if q %}q={{ q }}&{% endif %}page={{ page_obj.next_page_number }}">
                <i class="fa-solid fa-chevron-right"></i>
              </a>
            </li>
          {% endif %}
        </ul>
      </nav>
    </div>
    {% endif %}

    {% else %}
    <div class="card-body text-center py-5">
      <i class="fa-regular fa-folder-open fa-2x text-muted mb-3"></i>
      {% if q %}
        <p class="text-muted mb-3">No projects match "<strong>{{ q }}</strong>".</p>
        <a href="{% url 'project_list' %}" class="btn btn-outline-secondary btn-sm">Clear search</a>
      {% else %}
        <p class="text-muted mb-3">No projects found.</p>
        <a href="{% url 'config_record_create' %}" class="btn" style="background-color:#0079C2;color:#fff;">
          <i class="fa-solid fa-file-code me-1"></i>Create your first project via config
        </a>
      {% endif %}
    </div>
    {% endif %}
  </div>

</div>
{% endblock content %}
```

- [ ] **Step 2: Start the dev server and verify visually**

```bash
docker compose up
```

Navigate to `http://localhost:8000/workspace/projects/`. Verify:
- Page renders without errors
- Header shows "Projects" with two buttons
- Search box is present
- Table columns: Project Name, Owner, Created, Collaborators
- Empty state shows "No projects found." when no accessible projects exist

- [ ] **Step 3: Commit**

```bash
git add pipes/project/templates/project-list.html
git commit -m "feat(project): project listing page with search, pagination, and collaborator count"
```

---

## Task 5: Run the full test suite

- [ ] **Step 1: Run all affected tests together**

```bash
docker compose exec app python manage.py test pipes.configloader.tests.test_submit_api_bindings pipes.project.tests.test_project_list_view pipes.configloader.tests.test_submit_api --settings pipes.settings.local
```

Expected: all tests PASS with no errors or warnings.

- [ ] **Step 2: Run the existing submit API tests to confirm no regressions**

```bash
docker compose exec app python manage.py test pipes.configloader.tests --settings pipes.settings.local
```

Expected: all tests PASS.

- [ ] **Step 3: Commit if any fixes were needed**

If you had to make any fixes in the previous steps, commit them now:

```bash
git add -p
git commit -m "fix: correct regressions found during full test run"
```
