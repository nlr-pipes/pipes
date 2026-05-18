# Project Overview Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Redesign the project overview page with a modern card layout, breadcrumb fix, sidebar Overview link, Public/Private badge, and an HTMX-driven access groups management modal.

**Architecture:** `ProjectOverviewView` is extended to attach collaborator context (group bindings, admin flag) from the `Project` object via `ContentType`. Two new views — `ProjectAccessGroupAddView` and `ProjectAccessGroupRevokeView` — mirror the existing `configloader` equivalents and serve HTMX partial responses. The collaborators partial is a new template at `pipes/project/templates/partials/project-collaborators.html` that the modal renders.

**Tech Stack:** Django class-based views, Bootstrap 5 cards/modals, HTMX (`hx-post`, `hx-target`, `hx-swap`), Alpine.js (`x-data`, `@htmx:after-request`), Font Awesome icons.

---

## File Map

| Action | File |
|--------|------|
| Modify | `pipes/project/views/ProjectOverviewView.py` |
| Create | `pipes/project/views/ProjectAccessGroupAddView.py` |
| Create | `pipes/project/views/ProjectAccessGroupRevokeView.py` |
| Modify | `pipes/project/views/__init__.py` |
| Modify | `pipes/project/urls.py` |
| Modify | `pipes/project/templates/project-overview.html` |
| Modify | `pipes/project/templates/project-left-sidebar.html` |
| Create | `pipes/project/templates/partials/project-collaborators.html` |
| Create | `pipes/project/tests/test_project_overview_view.py` |
| Create | `pipes/project/tests/test_project_access_group_views.py` |

---

## Task 1: Extend ProjectOverviewView with collaborator context

**Files:**
- Modify: `pipes/project/views/ProjectOverviewView.py`
- Create: `pipes/project/tests/test_project_overview_view.py`

Context: `ProjectOverviewView` currently just fetches the `Project` by `pk` from the URL path and renders it. We need to attach RBAC context (is the request user an Admin?) and the group bindings so the template can show the Access Groups card and conditionally show the Manage Access button. Mirror the `_collaborators_context` pattern from `pipes/configloader/views/ConfigRecordCreateView.py`.

- [ ] **Step 1: Write the failing tests**

Create `pipes/project/tests/test_project_overview_view.py`:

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


def make_project(created_by):
    return Project.objects.create(
        metadata={
            'name': 'Test Project',
            'title': 'Test',
            'owner': {'first_name': 'Alice', 'last_name': 'Smith', 'email': 'a@b.com'},
            'scheduled_start': '2024-01-01',
            'scheduled_end': '2024-12-31',
        },
        created_by=created_by,
    )


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectOverviewContextTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Project)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.admin_role
        )
        self.url = reverse('project_overview', kwargs={'pk': self.project.pk})
        self.client.login(username='u1', password='pass')

    def test_is_admin_true_for_admin_user(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['is_admin'])

    def test_is_admin_false_for_viewer(self):
        viewer = User.objects.create_user(username='viewer', password='pass')
        ct = ContentType.objects.get_for_model(Project)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.project.pk, role=self.viewer_role
        )
        self.client.login(username='viewer', password='pass')
        response = self.client.get(self.url)
        self.assertFalse(response.context['is_admin'])

    def test_group_bindings_in_context(self):
        group = AccessGroup.objects.create(name='Alpha', created_by=self.user)
        ct = ContentType.objects.get_for_model(Project)
        GroupResourceBinding.objects.create(
            group=group, content_type=ct, object_id=self.project.pk
        )
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['group_bindings'].values_list('group__name', flat=True)), ['Alpha'])

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.project.tests.test_project_overview_view --settings pipes.settings.local
```

Expected: FAIL — `is_admin`, `group_bindings` not in context yet.

- [ ] **Step 3: Update ProjectOverviewView**

Replace the full contents of `pipes/project/views/ProjectOverviewView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.project.models import Project


def _collaborators_context(request, project):
    ct = ContentType.objects.get_for_model(Project)

    group_bindings = GroupResourceBinding.objects.filter(
        content_type=ct, object_id=project.pk
    ).select_related('group')

    collaborator_rows = []
    seen = set()

    for ub in UserResourceBinding.objects.filter(
        content_type=ct, object_id=project.pk
    ).select_related('user', 'role'):
        key = (ub.user_id, None)
        if key not in seen:
            seen.add(key)
            collaborator_rows.append({'user': ub.user, 'role': ub.role, 'group': None})

    for gb in group_bindings:
        for m in GroupMembership.objects.filter(group=gb.group).select_related('user', 'role'):
            key = (m.user_id, gb.group_id)
            if key not in seen:
                seen.add(key)
                collaborator_rows.append({'user': m.user, 'role': m.role, 'group': gb.group})

    collaborator_rows.sort(key=lambda r: (r['user'].email, r['group'].name if r['group'] else ''))

    return {
        'group_bindings': group_bindings,
        'collaborator_rows': collaborator_rows,
        'user_groups': AccessGroup.objects.filter(memberships__user=request.user),
        'is_admin': user_has_role_on_object(request.user, project, min_level=4),
        'creator': project.created_by,
    }


class ProjectOverviewView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        project = get_object_or_404(Project, pk=kwargs['pk'])
        ctx = {'project': project}
        ctx.update(_collaborators_context(request, project))
        return render(request, 'project-overview.html', ctx)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.project.tests.test_project_overview_view --settings pipes.settings.local
```

Expected: 4 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add pipes/project/views/ProjectOverviewView.py pipes/project/tests/test_project_overview_view.py
git commit -m "feat(project): attach collaborator context to ProjectOverviewView"
```

---

## Task 2: Add ProjectAccessGroupAddView and ProjectAccessGroupRevokeView

**Files:**
- Create: `pipes/project/views/ProjectAccessGroupAddView.py`
- Create: `pipes/project/views/ProjectAccessGroupRevokeView.py`
- Modify: `pipes/project/views/__init__.py`
- Modify: `pipes/project/urls.py`
- Create: `pipes/project/tests/test_project_access_group_views.py`

Context: These views mirror `ConfigRecordAccessGroupAddView` and `ConfigRecordAccessGroupRevokeView` in `pipes/configloader/views/`. They POST HTMX responses and re-render the `partials/project-collaborators.html` partial. The revoke view must also check that at least one Admin binding remains before deleting (same last-admin guard as the config equivalent).

- [ ] **Step 1: Write the failing tests**

Create `pipes/project/tests/test_project_access_group_views.py`:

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


def make_project(created_by):
    return Project.objects.create(
        metadata={
            'name': 'Test Project',
            'title': '',
            'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'},
            'scheduled_start': '2024-01-01',
            'scheduled_end': '2024-12-31',
        },
        created_by=created_by,
    )


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectAccessGroupAddViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Project)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.admin_role
        )
        self.group = AccessGroup.objects.create(name='Team A', created_by=self.user)
        GroupMembership.objects.create(user=self.user, group=self.group, role=self.admin_role)
        self.url = reverse('project_access_group_add', kwargs={'pk': self.project.pk})
        self.client.login(username='u1', password='pass')

    def test_add_group_creates_binding(self):
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 200)
        ct = ContentType.objects.get_for_model(Project)
        self.assertTrue(
            GroupResourceBinding.objects.filter(
                group=self.group, content_type=ct, object_id=self.project.pk
            ).exists()
        )

    def test_add_duplicate_group_returns_error(self):
        ct = ContentType.objects.get_for_model(Project)
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.project.pk
        )
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'already has access')

    def test_non_admin_forbidden(self):
        viewer = User.objects.create_user(username='viewer', password='pass')
        viewer_role = make_role('Viewer', 1)
        ct = ContentType.objects.get_for_model(Project)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.project.pk, role=viewer_role
        )
        self.client.login(username='viewer', password='pass')
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 403)


class ProjectAccessGroupRevokeViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Project)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.admin_role
        )
        self.group = AccessGroup.objects.create(name='Team A', created_by=self.user)
        GroupMembership.objects.create(user=self.user, group=self.group, role=self.admin_role)
        self.binding = GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.project.pk
        )
        self.url = reverse('project_access_group_revoke', kwargs={'pk': self.project.pk, 'gid': self.group.pk})
        self.client.login(username='u1', password='pass')

    def test_revoke_deletes_binding(self):
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(GroupResourceBinding.objects.filter(pk=self.binding.pk).exists())

    def test_non_admin_forbidden(self):
        viewer = User.objects.create_user(username='viewer', password='pass')
        viewer_role = make_role('Viewer', 1)
        ct = ContentType.objects.get_for_model(Project)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.project.pk, role=viewer_role
        )
        self.client.login(username='viewer', password='pass')
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 403)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.project.tests.test_project_access_group_views --settings pipes.settings.local
```

Expected: FAIL — URLs don't exist yet.

- [ ] **Step 3: Create ProjectAccessGroupAddView**

Create `pipes/project/views/ProjectAccessGroupAddView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.project.models import Project


def _render_collaborators_partial(request, project, error=None):
    from pipes.project.views.ProjectOverviewView import _collaborators_context
    ctx = _collaborators_context(request, project)
    ctx['project'] = project
    ctx['error'] = error
    return render(request, 'partials/project-collaborators.html', ctx)


class ProjectAccessGroupAddView(LoginRequiredMixin, View):

    def post(self, request, pk):
        project = get_object_or_404(Project, pk=pk)
        if not user_has_role_on_object(request.user, project, min_level=4):
            return HttpResponseForbidden()

        group_id = request.POST.get('group_id')
        group = get_object_or_404(AccessGroup, pk=group_id)
        if not GroupMembership.objects.filter(user=request.user, group=group, role__level__gte=4).exists():
            return HttpResponseForbidden()

        ct = ContentType.objects.get_for_model(Project)
        _, created = GroupResourceBinding.objects.get_or_create(
            group=group, content_type=ct, object_id=project.pk,
        )
        if not created:
            error = f'"{group.name}" already has access to this project.'
            return _render_collaborators_partial(request, project, error=error)

        return _render_collaborators_partial(request, project)
```

- [ ] **Step 4: Create ProjectAccessGroupRevokeView**

Create `pipes/project/views/ProjectAccessGroupRevokeView.py`:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.project.models import Project
from pipes.project.views.ProjectAccessGroupAddView import _render_collaborators_partial


def _last_admin_check(project, exclude_grb_pk=None):
    ct = ContentType.objects.get_for_model(Project)

    if UserResourceBinding.objects.filter(
        content_type=ct, object_id=project.pk, role__level__gte=4
    ).exists():
        return True

    grb_qs = GroupResourceBinding.objects.filter(content_type=ct, object_id=project.pk)
    if exclude_grb_pk:
        grb_qs = grb_qs.exclude(pk=exclude_grb_pk)

    return GroupMembership.objects.filter(
        role__level__gte=4,
        group__resource_bindings__in=grb_qs,
    ).exists()


class ProjectAccessGroupRevokeView(LoginRequiredMixin, View):

    def post(self, request, pk, gid):
        project = get_object_or_404(Project, pk=pk)
        if not user_has_role_on_object(request.user, project, min_level=4):
            return HttpResponseForbidden()

        ct = ContentType.objects.get_for_model(Project)
        binding = GroupResourceBinding.objects.filter(
            group_id=gid, content_type=ct, object_id=project.pk
        ).first()

        if binding is None:
            return _render_collaborators_partial(request, project)

        if not _last_admin_check(project, exclude_grb_pk=binding.pk):
            error = 'Cannot revoke: at least one Admin must remain on this project.'
            return _render_collaborators_partial(request, project, error=error)

        binding.delete()
        return _render_collaborators_partial(request, project)
```

- [ ] **Step 5: Register views in `__init__.py`**

Replace the full contents of `pipes/project/views/__init__.py`:

```python
from .MilestoneListView import MilestoneListView
from .ProjectAccessGroupAddView import ProjectAccessGroupAddView
from .ProjectAccessGroupRevokeView import ProjectAccessGroupRevokeView
from .ProjectContextMixin import ProjectContextMixin
from .ProjectListView import ProjectListView
from .ProjectOverviewView import ProjectOverviewView
from .ProjectPipelineView import ProjectPipelineView
from .ProjectTimelineView import ProjectTimelineView
```

- [ ] **Step 6: Add URL patterns**

Replace the full contents of `pipes/project/urls.py`:

```python
from django.urls import path

from .views import *


urlpatterns = [
    # Workspace-related URLs
    path("workspace/projects/", ProjectListView.as_view(), name="project_list"),
    path("workspace/milestones/", MilestoneListView.as_view(), name="milestone_list"),

    # Project-related URLs
    path("project/<int:pk>/overview/", ProjectOverviewView.as_view(), name="project_overview"),
    path("project/pipeline/", ProjectPipelineView.as_view(), name="project_pipeline"),
    path("project/timeline/", ProjectTimelineView.as_view(), name="project_timeline"),

    # Project access group management
    path("project/<int:pk>/access/group/add/", ProjectAccessGroupAddView.as_view(), name="project_access_group_add"),
    path("project/<int:pk>/access/group/<int:gid>/revoke/", ProjectAccessGroupRevokeView.as_view(), name="project_access_group_revoke"),
]
```

- [ ] **Step 7: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.project.tests.test_project_access_group_views --settings pipes.settings.local
```

Expected: 5 tests PASS.

- [ ] **Step 8: Commit**

```bash
git add pipes/project/views/ProjectAccessGroupAddView.py pipes/project/views/ProjectAccessGroupRevokeView.py pipes/project/views/__init__.py pipes/project/urls.py pipes/project/tests/test_project_access_group_views.py
git commit -m "feat(project): add access group add/revoke views for project"
```

---

## Task 3: Create the project collaborators partial template

**Files:**
- Create: `pipes/project/templates/partials/project-collaborators.html`

Context: This partial is rendered by both `_render_collaborators_partial` in `ProjectAccessGroupAddView` and by the overview template's modal. It mirrors `pipes/configloader/templates/partials/config-record-collaborators.html` but references `project_access_group_add` and `project_access_group_revoke` URL names. The wrapping `div` must use `id="project-collaborators-panel-body"` as the HTMX swap target.

- [ ] **Step 1: Create the partial**

Create `pipes/project/templates/partials/project-collaborators.html`:

```html
{# pipes/project/templates/partials/project-collaborators.html #}
<div id="project-collaborators-panel-body">

  {% if error %}
  <div class="alert alert-danger py-2 px-3 small mb-3">{{ error }}</div>
  {% endif %}

  <h6 class="small fw-semibold text-uppercase text-muted mb-2">Collaborators</h6>
  {% if collaborator_rows %}
  <div class="table-responsive mb-3">
    <table class="table table-sm k-table mb-0" style="font-size:0.8rem;">
      <thead>
        <tr>
          <th scope="col">Email</th>
          <th scope="col">Full Name</th>
          <th scope="col">Group</th>
          <th scope="col">Role</th>
        </tr>
      </thead>
      <tbody>
        {% for row in collaborator_rows %}
        <tr>
          <td>{{ row.user.email }}</td>
          <td>{{ row.user.get_full_name|default:"—" }}</td>
          <td>{{ row.group.name|default:"—" }}</td>
          <td>
            {% with rn=row.role.name %}
            <span class="badge rounded-pill" style="font-size:0.65rem;background-color:{% if rn == 'Admin' %}#0079C2{% elif rn == 'Editor' %}#7DA544{% elif rn == 'Contributor' %}#00A3E4{% else %}#626D72{% endif %};">
              {{ rn }}
            </span>
            {% endwith %}
          </td>
        </tr>
        {% endfor %}
      </tbody>
    </table>
  </div>
  {% else %}
  <p class="text-muted small mb-3">No collaborators yet.</p>
  {% endif %}

  {% if is_admin %}
  <hr class="my-4">

  <h6 class="small fw-semibold text-uppercase text-muted mb-2">Add a Group</h6>
  <form hx-post="{% url 'project_access_group_add' project.pk %}"
        hx-target="#project-collaborators-panel-body"
        hx-swap="outerHTML"
        class="mb-3">
    {% csrf_token %}
    <select name="group_id" class="form-select form-select-sm mb-2">
      <option value="">— Select group —</option>
      {% for group in user_groups %}
      <option value="{{ group.pk }}">{{ group.name }}</option>
      {% endfor %}
    </select>
    <button type="submit" class="btn w-100" style="background-color:#0079C2;color:#fff;">
      Grant Group Access
    </button>
  </form>

  <h6 class="small fw-semibold text-uppercase text-muted mb-2">Groups with Access</h6>
  {% if group_bindings %}
  <ul class="list-unstyled mb-3">
    {% for binding in group_bindings %}
    <li class="d-flex justify-content-between align-items-center mb-1 small">
      <span>{{ binding.group.name }}</span>
      <span class="d-flex align-items-center gap-2">
        <span class="badge rounded-pill text-bg-secondary" style="font-size:0.65rem;">
          {{ binding.group.memberships.count }} member{{ binding.group.memberships.count|pluralize }}
        </span>
        <form hx-post="{% url 'project_access_group_revoke' project.pk binding.group.pk %}"
              hx-target="#project-collaborators-panel-body"
              hx-swap="outerHTML">
          {% csrf_token %}
          <button type="submit" class="btn btn-link btn-sm text-danger p-0" title="Revoke access">
            <i class="fa-solid fa-xmark"></i>
          </button>
        </form>
      </span>
    </li>
    {% endfor %}
  </ul>
  {% else %}
  <p class="text-muted small mb-3">No groups.</p>
  {% endif %}
  {% endif %}

  <hr class="my-4">
  <a href="{% url 'access_group_list' %}" class="small text-muted">
    <i class="fa-solid fa-arrow-right me-1"></i>Manage your groups
  </a>

</div>
```

- [ ] **Step 2: Commit**

```bash
git add pipes/project/templates/partials/project-collaborators.html
git commit -m "feat(project): add project collaborators partial template"
```

---

## Task 4: Update project left sidebar — add Overview link

**Files:**
- Modify: `pipes/project/templates/project-left-sidebar.html`

Context: The left sidebar currently starts with Pipeline under an "Overview" heading. The heading is just a label — there is no link for the overview page itself. We need to add Overview as the first `nav-item` in the first `ul`, above Pipeline, linking to `project_overview` with `pk` passed via query context. All other sidebar pages pass `project` in context via `ProjectContextMixin` using `?k=`. However, `ProjectOverviewView` now uses `<int:pk>` path param. The sidebar needs the `project` object in context to build the URL — it is already available on all project pages because `ProjectContextMixin.get_context_data` sets `context['project']`.

**Important:** The sidebar is included via `{% include "project-left-sidebar.html" %}`. All project sub-pages (pipeline, phases, etc.) still pass `project` in context via `ProjectContextMixin`. `ProjectOverviewView` also now puts `project` in context. So `project.pk` is always available in the sidebar.

- [ ] **Step 1: Add Overview nav item to the sidebar**

Replace the full contents of `pipes/project/templates/project-left-sidebar.html`:

```html
<div class="p-2 small">
  <h5 class="ps-3 mb-3 left-sidebar-section-title">
    Overview
  </h5>
  <ul class="nav nav-pills flex-column">
    <li class="nav-item mb-1">
      <a href="{% url 'project_overview' project.pk %}" class="nav-link {% if request.resolver_match.url_name == 'project_overview' %}active{% endif %}" title="Overview" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-house"></i><span class="nav-label">Overview</span>
      </a>
    </li>
    <li class="nav-item mb-1">
      <a href="{% url 'project_pipeline' %}" class="nav-link {% if request.resolver_match.url_name == 'project_pipeline' %}active{% endif %}" title="Pipeline" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-sitemap"></i><span class="nav-label">Pipeline</span>
      </a>
    </li>
    <li class="nav-item mb-1">
      <a href="{% url 'project_phase_list' %}" class="nav-link {% if request.resolver_match.url_name == 'project_phase_list' %}active{% endif %}" title="Phases" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-bars-staggered"></i><span class="nav-label">Phases</span>
      </a>
    </li>
    <li class="nav-item mb-1">
      <a href="{% url 'project_timeline' %}" class="nav-link {% if request.resolver_match.url_name == 'project_timeline' %}active{% endif %}" title="Timeline" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-regular fa-calendar-days"></i><span class="nav-label">Timeline</span>
      </a>
    </li>
  </ul>

  <hr class="my-4">

  <h5 class="ps-3 mb-3 left-sidebar-section-title">
    Modeling
  </h5>
  <ul class="nav nav-pills flex-column">
    <li class="nav-item mb-1">
      <a href="{% url 'project_cosimulation_list' %}" class="nav-link {% if request.resolver_match.url_name == 'project_cosimulation_list' %}active{% endif %}" title="CoSimulations" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-network-wired"></i><span class="nav-label">CoSimulations</span>
      </a>
    </li>
    <li class="nav-item mb-1">
      <a href="{% url 'project_cosimulationrun_list' %}" class="nav-link {% if request.resolver_match.url_name == 'project_cosimulationrun_list' %}active{% endif %}" title="CoSimulation Runs" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-gears"></i><span class="nav-label">CoSimulation Runs</span>
      </a>
    </li>
    <li class="nav-item mb-1">
      <a href="{% url 'project_model_list' %}" class="nav-link {% if request.resolver_match.url_name == 'project_model_list' %}active{% endif %}" title="Models" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-cubes"></i><span class="nav-label">Models</span>
      </a>
    </li>
    <li class="nav-item mb-1">
      <a href="{% url 'project_modelrun_list' %}" class="nav-link {% if request.resolver_match.url_name == 'project_modelrun_list' %}active{% endif %}" title="Model Runs" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-gear"></i><span class="nav-label">Model Runs</span>
      </a>
    </li>
    <li class="nav-item mb-1">
      <a href="{% url 'project_handoff_list' %}" class="nav-link {% if request.resolver_match.url_name == 'project_handoff_list' %}active{% endif %}" title="Handoffs" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-handshake"></i><span class="nav-label">Handoffs</span>
      </a>
    </li>
    <li class="nav-item mb-1">
      <a href="{% url 'project_team_list' %}" class="nav-link {% if request.resolver_match.url_name == 'project_team_list' %}active{% endif %}" title="Teams" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-user-group"></i><span class="nav-label">Teams</span>
      </a>
    </li>
  </ul>

  <hr class="my-4">

  <h5 class="ps-3 mb-3 left-sidebar-section-title">
    Data
  </h5>
  <ul class="nav nav-pills flex-column">
    <li class="nav-item mb-1">
      <a href="{% url 'project_dataset_list' %}" class="nav-link {% if request.resolver_match.url_name == 'project_dataset_list' %}active{% endif %}" title="Datasets" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-table-list"></i><span class="nav-label">Datasets</span>
      </a>
    </li>
    <li class="nav-item mb-1">
      <a href="{% url 'project_task_list' %}" class="nav-link {% if request.resolver_match.url_name == 'project_task_list' %}active{% endif %}" title="Tasks" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-list-ul"></i><span class="nav-label">Tasks</span>
      </a>
    </li>
  </ul>

  <hr class="my-4">

  <h5 class="ps-3 mb-3 left-sidebar-section-title">
    Settings
  </h5>
  <ul class="nav nav-pills flex-column">
    <li class="nav-item mb-1">
      <a href="{% url 'access_role_list' %}" class="nav-link {% if request.resolver_match.url_name == 'access_role_list' %}active{% endif %}" title="Permissions" data-bs-toggle="tooltip" data-bs-placement="right">
        <i class="fa-solid fa-user-shield"></i><span class="nav-label">Access Controls</span>
      </a>
    </li>
  </ul>
</div>
```

- [ ] **Step 2: Commit**

```bash
git add pipes/project/templates/project-left-sidebar.html
git commit -m "feat(project): add Overview link to project left sidebar"
```

---

## Task 5: Redesign project-overview.html

**Files:**
- Modify: `pipes/project/templates/project-overview.html`

Context: Replace the current layout with a modern card-based design. Key requirements from ADR 0005 Section 3:
- Breadcrumb: `Workspace / Projects / Project(<name>)` — already done in template, keep it.
- Page header: project name (`h4 fw-semibold`), title as muted subtitle, Active/Inactive badge, Public/Private badge (`Project.is_public`), and Manage Access button (Admin only).
- Left col (`col-lg-8`): Description, Schedule, Milestones, Assumptions, Requirements cards.
- Right col (`col-lg-4`): Creator card, Owner card, Access Groups card, Scenarios, Sensitivities.
- Access Groups management modal (Bootstrap + HTMX partial, Alpine `x-data` reload-on-close).
- `container-fluid` per CLAUDE.md convention for post-login pages.

- [ ] **Step 1: Rewrite the overview template**

Replace the full contents of `pipes/project/templates/project-overview.html`:

```html
{% extends "base.html" %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'workspace' %}">Workspace</a></li>
      <li class="breadcrumb-item"><a href="{% url 'project_list' %}">Projects</a></li>
      <li class="breadcrumb-item active" aria-current="page"><a href="{% url 'project_overview' project.pk %}">Project({{ project.metadata.name }})</a></li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "project-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  <!-- Page header -->
  <div class="d-flex justify-content-between align-items-start mb-4">
    <div>
      <h4 class="mb-1 fw-semibold">{{ project.metadata.name }}</h4>
      {% if project.metadata.title %}
        <p class="text-muted small mb-0">{{ project.metadata.title }}</p>
      {% endif %}
    </div>
    <div class="d-flex align-items-center gap-2">
      <span class="badge {% if project.is_active %}text-bg-success{% else %}text-bg-secondary{% endif %}">
        {% if project.is_active %}Active{% else %}Inactive{% endif %}
      </span>
      {% if project.is_public %}
        <span class="badge" style="background-color:#7DA544;">Public</span>
      {% else %}
        <span class="badge" style="background-color:#626D72;">Private</span>
      {% endif %}
      {% if is_admin %}
      <button type="button" class="btn btn-sm" style="background-color:#0079C2;color:#fff;"
              data-bs-toggle="modal" data-bs-target="#accessGroupsModal">
        <i class="fa-solid fa-users me-1"></i>Manage Access
      </button>
      {% endif %}
    </div>
  </div>

  <div class="row g-4">

    <!-- Left column: Project Information -->
    <div class="col-lg-8">

      {% if project.metadata.description %}
      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header bg-transparent border-bottom">
          <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-align-left me-2" style="color:#0079C2;"></i>Description</h6>
        </div>
        <div class="card-body">
          <p class="mb-0 small">{{ project.metadata.description }}</p>
        </div>
      </div>
      {% endif %}

      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header bg-transparent border-bottom">
          <h6 class="mb-0 fw-semibold"><i class="fa-regular fa-calendar-days me-2" style="color:#0079C2;"></i>Schedule</h6>
        </div>
        <div class="card-body">
          <div class="row">
            <div class="col-sm-6">
              <p class="text-muted small mb-1">Start Date</p>
              <p class="mb-0">{{ project.metadata.scheduled_start|date:"F j, Y" }}</p>
            </div>
            <div class="col-sm-6">
              <p class="text-muted small mb-1">End Date</p>
              <p class="mb-0">{{ project.metadata.scheduled_end|date:"F j, Y" }}</p>
            </div>
          </div>
        </div>
      </div>

      {% if project.metadata.milestones %}
      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header bg-transparent border-bottom">
          <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-flag me-2" style="color:#0079C2;"></i>Milestones</h6>
        </div>
        <div class="card-body p-0">
          <table class="table table-sm mb-0">
            <thead class="table-light">
              <tr>
                <th>Name</th>
                <th>Date</th>
                <th>Description</th>
              </tr>
            </thead>
            <tbody>
              {% for m in project.metadata.milestones %}
              <tr>
                <td class="small">{{ m.name }}</td>
                <td class="small">{{ m.date|date:"Y-m-d" }}</td>
                <td class="text-muted small">{{ m.description|default:"—" }}</td>
              </tr>
              {% endfor %}
            </tbody>
          </table>
        </div>
      </div>
      {% endif %}

      {% if project.metadata.assumptions %}
      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header bg-transparent border-bottom">
          <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-lightbulb me-2" style="color:#0079C2;"></i>Assumptions</h6>
        </div>
        <div class="card-body p-0">
          <table class="table table-sm mb-0">
            <thead class="table-light"><tr><th>Name</th><th>Description</th></tr></thead>
            <tbody>
              {% for a in project.metadata.assumptions %}
              <tr>
                <td class="small">{{ a.name }}</td>
                <td class="text-muted small">{{ a.description|default:"—" }}</td>
              </tr>
              {% endfor %}
            </tbody>
          </table>
        </div>
      </div>
      {% endif %}

      {% if project.metadata.requirements %}
      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header bg-transparent border-bottom">
          <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-list-check me-2" style="color:#0079C2;"></i>Requirements</h6>
        </div>
        <div class="card-body p-0">
          <table class="table table-sm mb-0">
            <thead class="table-light"><tr><th>Name</th><th>Value</th></tr></thead>
            <tbody>
              {% for r in project.metadata.requirements %}
              <tr>
                <td class="small">{{ r.name }}</td>
                <td class="text-muted small">{{ r.value }}</td>
              </tr>
              {% endfor %}
            </tbody>
          </table>
        </div>
      </div>
      {% endif %}

    </div>

    <!-- Right column: Creator & Access -->
    <div class="col-lg-4">

      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header bg-transparent border-bottom">
          <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-circle-info me-2" style="color:#0079C2;"></i>Creator</h6>
        </div>
        <div class="card-body small">
          <p class="text-muted mb-1">Created by</p>
          <p class="mb-2">{{ project.created_by.get_full_name|default:project.created_by.email|default:"—" }}</p>
          <p class="text-muted mb-1">Created</p>
          <p class="mb-2">{{ project.created_at|date:"Y-m-d" }}</p>
          <p class="text-muted mb-1">Last Updated</p>
          <p class="mb-0">{{ project.updated_at|date:"Y-m-d" }}</p>
        </div>
      </div>

      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header bg-transparent border-bottom">
          <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-user me-2" style="color:#0079C2;"></i>Owner</h6>
        </div>
        <div class="card-body small">
          <p class="text-muted mb-1">Name</p>
          <p class="mb-2">{{ project.metadata.owner.first_name }} {{ project.metadata.owner.last_name }}</p>
          <p class="text-muted mb-1">Email</p>
          <p class="mb-0">{{ project.metadata.owner.email|default:"—" }}</p>
        </div>
      </div>

      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header bg-transparent border-bottom d-flex justify-content-between align-items-center">
          <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-users me-2" style="color:#0079C2;"></i>Access Groups</h6>
        </div>
        <div class="card-body small">
          {% if group_bindings %}
            <ul class="list-unstyled mb-0">
              {% for binding in group_bindings %}
              <li class="mb-1">
                <a href="{% url 'access_group_detail' binding.group.pk %}">{{ binding.group.name }}</a>
                <span class="text-muted ms-1">({{ binding.group.memberships.count }} member{{ binding.group.memberships.count|pluralize }})</span>
              </li>
              {% endfor %}
            </ul>
          {% else %}
            <p class="text-muted mb-0">No access groups.</p>
          {% endif %}
        </div>
      </div>

      {% if project.metadata.scenarios %}
      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header bg-transparent border-bottom">
          <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-diagram-project me-2" style="color:#0079C2;"></i>Scenarios</h6>
        </div>
        <ul class="list-group list-group-flush">
          {% for s in project.metadata.scenarios %}
          <li class="list-group-item small">
            <div class="fw-medium">{{ s.name }}</div>
            {% if s.description %}<div class="text-muted">{{ s.description }}</div>{% endif %}
          </li>
          {% endfor %}
        </ul>
      </div>
      {% endif %}

      {% if project.metadata.sensitivities %}
      <div class="card border-0 shadow-sm mb-4">
        <div class="card-header bg-transparent border-bottom">
          <h6 class="mb-0 fw-semibold"><i class="fa-solid fa-sliders me-2" style="color:#0079C2;"></i>Sensitivities</h6>
        </div>
        <ul class="list-group list-group-flush">
          {% for s in project.metadata.sensitivities %}
          <li class="list-group-item small">
            <div class="fw-medium">{{ s.name }}</div>
            {% if s.description %}<div class="text-muted">{{ s.description }}</div>{% endif %}
          </li>
          {% endfor %}
        </ul>
      </div>
      {% endif %}

    </div>
  </div>

  {% if is_admin %}
  <div class="modal fade" id="accessGroupsModal" tabindex="-1" aria-labelledby="accessGroupsModalLabel" aria-hidden="true"
       x-data="{ changed: false }"
       @htmx:after-request.window="changed = true">
    <div class="modal-dialog modal-dialog-scrollable" style="max-width:520px;">
      <div class="modal-content">
        <div class="modal-header">
          <h6 class="modal-title fw-semibold" id="accessGroupsModalLabel">
            <i class="fa-solid fa-users me-2"></i>Manage Access
          </h6>
          <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
        </div>
        <div class="modal-body">
          {% include "partials/project-collaborators.html" %}
        </div>
      </div>
    </div>
  </div>
  <script>
    document.getElementById('accessGroupsModal').addEventListener('hidden.bs.modal', function () {
      const el = this;
      if (el._x_dataStack && el._x_dataStack[0].changed) {
        window.location.reload();
      }
    });
  </script>
  {% endif %}

</div>
{% endblock content %}
```

- [ ] **Step 2: Commit**

```bash
git add pipes/project/templates/project-overview.html
git commit -m "feat(project): redesign project overview page with cards, badges, and access modal"
```

---

## Self-Review

**Spec coverage check:**

| ADR 0005 §3 requirement | Covered by |
|-------------------------|------------|
| Breadcrumb: Workspace / Projects / Project(`<name>`) | Task 5 template |
| Overview in left sidebar above Pipeline | Task 4 |
| `is_public` Public/Private badge | Task 5 template |
| Project Information section (Description, Schedule, Milestones, Assumptions, Requirements) | Task 5 template |
| Creator & Access section (Creator card, Owner card, Access Groups card, Scenarios, Sensitivities) | Task 5 template |
| Access Groups modal with HTMX add/revoke | Tasks 2, 3, 5 |
| Admin-only Manage Access button | Task 5 template |
| `_collaborators_context` on view | Task 1 |
| Dedicated add/revoke views | Task 2 |
| Tests for view context | Task 1 |
| Tests for add/revoke views | Task 2 |

**Placeholder scan:** None found. All code blocks are complete.

**Type consistency:** `_render_collaborators_partial` in `ProjectAccessGroupAddView` is imported by `ProjectAccessGroupRevokeView` — consistent. `_collaborators_context` in `ProjectOverviewView` is imported by `ProjectAccessGroupAddView` — consistent. `project-collaborators-panel-body` div ID matches `hx-target` in partial — consistent.
