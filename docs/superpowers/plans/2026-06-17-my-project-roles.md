# My Project Roles Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the `AccessRoleListView` placeholder with a "My Project Roles" table showing all projects the user can access, with merged project cells for multi-group bindings.

**Architecture:** The view queries `UserResourceBinding` and `GroupResourceBinding` in two bulk queries (no N+1), combines and groups results by project, then passes `project_groups` context to a fully rewritten template. One task — view + template together since they are tightly coupled and neither is independently testable without the other.

**Tech Stack:** Django 6.0.x, Django templates, Bootstrap 5, Font Awesome

## Global Constraints

- Run tests: `docker compose exec app python manage.py test pipes.access --settings pipes.settings.local`
- Only `Entity` objects with `kind='project'` and `family='default'` are shown
- Context key: `project_groups` — list of dicts with `project`, `rowspan`, `rows`
- Each `rows` item: `{group_label, role, role_description}`
- Role badge colors: Admin=`#0079C2`, Editor=`#7DA544`, Contributor=`#00A3E4`, Viewer=`#626D72`
- "Direct" group label uses light-gray badge: `background:#dee2e6; color:#212529`
- Template: `container-fluid px-4 my-4`, `table k-table`

---

## File Map

| Action | File |
|--------|------|
| Modify | `pipes/access/views/AccessRoleListView.py` |
| Modify | `pipes/access/templates/access-role-list.html` |
| Modify | `pipes/access/tests/test_views.py` (add `AccessRoleListViewTest`) |

---

## Task 1: My Project Roles — view + template + tests

**Files:**
- Modify: `pipes/access/views/AccessRoleListView.py`
- Modify: `pipes/access/templates/access-role-list.html`
- Modify: `pipes/access/tests/test_views.py`

- [ ] **Step 1: Write failing tests**

Add to the bottom of `pipes/access/tests/test_views.py`:

```python
from pipes.access.models import UserResourceBinding
from pipes.domain.models import Entity, EntityVersion


def make_project(name, user=None):
    from django.contrib.contenttypes.models import ContentType
    e = Entity.objects.create(family='default', kind='project', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'title': '', 'description': '',
                  'owner': {'first_name': '', 'last_name': '', 'email': '', 'organization': ''},
                  'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31'},
    )
    return e


class AccessRoleListViewTest(TestCase):

    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.editor_role = make_role('Editor', 3)
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='ruser', password='pass')
        self.other = User.objects.create_user(username='rother', password='pass')
        self.client.force_login(self.user)

    def _project_ct(self):
        from django.contrib.contenttypes.models import ContentType
        return ContentType.objects.get_for_model(Entity)

    def test_unauthenticated_redirects(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse('access_role_list')).status_code, 302)

    def test_returns_200(self):
        self.assertEqual(self.client.get(reverse('access_role_list')).status_code, 200)

    def test_empty_state_when_no_bindings(self):
        response = self.client.get(reverse('access_role_list'))
        self.assertEqual(response.context['project_groups'], [])

    def test_direct_binding_appears(self):
        project = make_project('Alpha', self.user)
        ct = self._project_ct()
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=project.pk, role=self.admin_role
        )
        response = self.client.get(reverse('access_role_list'))
        pgs = response.context['project_groups']
        self.assertEqual(len(pgs), 1)
        self.assertEqual(pgs[0]['project'].pk, project.pk)
        self.assertEqual(pgs[0]['rowspan'], 1)
        self.assertEqual(pgs[0]['rows'][0]['group_label'], 'Direct')
        self.assertEqual(pgs[0]['rows'][0]['role'].name, 'Admin')

    def test_group_binding_appears(self):
        project = make_project('Beta', self.user)
        ct = self._project_ct()
        group = make_group('GroupB', self.user, self.editor_role)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=project.pk)
        response = self.client.get(reverse('access_role_list'))
        pgs = response.context['project_groups']
        self.assertEqual(len(pgs), 1)
        self.assertEqual(pgs[0]['rows'][0]['group_label'], 'GroupB')
        self.assertEqual(pgs[0]['rows'][0]['role'].name, 'Editor')

    def test_two_groups_same_project_merged_rowspan(self):
        project = make_project('Gamma', self.user)
        ct = self._project_ct()
        g1 = make_group('GOne', self.user, self.viewer_role)
        g2 = AccessGroup.objects.create(name='GTwo')
        GroupMembership.objects.create(user=self.user, group=g2, role=self.editor_role)
        GroupResourceBinding.objects.create(group=g1, content_type=ct, object_id=project.pk)
        GroupResourceBinding.objects.create(group=g2, content_type=ct, object_id=project.pk)
        response = self.client.get(reverse('access_role_list'))
        pgs = response.context['project_groups']
        self.assertEqual(len(pgs), 1)
        self.assertEqual(pgs[0]['rowspan'], 2)
        self.assertEqual(len(pgs[0]['rows']), 2)

    def test_does_not_show_other_users_bindings(self):
        project = make_project('Delta', self.other)
        ct = self._project_ct()
        UserResourceBinding.objects.create(
            user=self.other, content_type=ct, object_id=project.pk, role=self.admin_role
        )
        response = self.client.get(reverse('access_role_list'))
        self.assertEqual(response.context['project_groups'], [])

    def test_direct_and_group_binding_both_shown(self):
        project = make_project('Epsilon', self.user)
        ct = self._project_ct()
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=project.pk, role=self.admin_role
        )
        group = make_group('GEps', self.user, self.viewer_role)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=project.pk)
        response = self.client.get(reverse('access_role_list'))
        pgs = response.context['project_groups']
        self.assertEqual(len(pgs), 1)
        self.assertEqual(pgs[0]['rowspan'], 2)
        labels = [r['group_label'] for r in pgs[0]['rows']]
        self.assertIn('Direct', labels)
        self.assertIn('GEps', labels)
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
docker compose exec app python manage.py test pipes.access.tests.test_views.AccessRoleListViewTest --settings pipes.settings.local 2>&1 | tail -8
```

Expected: errors — `project_groups` key not in context.

- [ ] **Step 3: Rewrite the view**

Replace `pipes/access/views/AccessRoleListView.py` entirely:

```python
from itertools import groupby

from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.views.generic import TemplateView

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.views.AccessGroupListView import _section_from_request
from pipes.domain.models import Entity


class AccessRoleListView(LoginRequiredMixin, TemplateView):
    template_name = "access-role-list.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['section'] = _section_from_request(self.request)
        user = self.request.user
        project_ct = ContentType.objects.get_for_model(Entity)

        rows = []

        # Direct bindings (UserResourceBinding)
        for b in UserResourceBinding.objects.filter(
            user=user, content_type=project_ct,
        ).select_related('role'):
            project = Entity.objects.filter(pk=b.object_id, kind='project').first()
            if project:
                rows.append({
                    'project': project,
                    'group_label': 'Direct',
                    'role': b.role,
                    'role_description': b.role.description or '—',
                })

        # Group bindings (GroupResourceBinding via user's memberships)
        group_bindings = list(
            GroupResourceBinding.objects.filter(
                group__memberships__user=user,
                content_type=project_ct,
            ).select_related('group').distinct()
        )

        if group_bindings:
            membership_role = {
                m.group_id: m.role
                for m in GroupMembership.objects.filter(
                    user=user,
                    group_id__in=[b.group_id for b in group_bindings],
                ).select_related('role')
            }
            for b in group_bindings:
                project = Entity.objects.filter(pk=b.object_id, kind='project').first()
                role = membership_role.get(b.group_id)
                if project and role:
                    rows.append({
                        'project': project,
                        'group_label': b.group.name,
                        'role': role,
                        'role_description': role.description or '—',
                    })

        # Sort and group by project
        rows.sort(key=lambda r: (r['project'].name, r['group_label']))

        project_groups = []
        for project, group_rows in groupby(rows, key=lambda r: r['project'].pk):
            group_rows = list(group_rows)
            project_groups.append({
                'project': group_rows[0]['project'],
                'rowspan': len(group_rows),
                'rows': [
                    {
                        'group_label': r['group_label'],
                        'role': r['role'],
                        'role_description': r['role_description'],
                    }
                    for r in group_rows
                ],
            })

        ctx['project_groups'] = project_groups
        return ctx
```

- [ ] **Step 4: Run tests — all should pass**

```bash
docker compose exec app python manage.py test pipes.access.tests.test_views.AccessRoleListViewTest --settings pipes.settings.local 2>&1 | tail -8
```

Expected: 8/8 pass.

- [ ] **Step 5: Rewrite the template**

Replace `pipes/access/templates/access-role-list.html` entirely:

```html
{% extends "base.html" %}

{% block title %}My Project Roles | PIPES{% endblock %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      {% if section == 'myproject' %}
        <li class="breadcrumb-item"><a href="{% url 'myproject' %}">MyProject</a></li>
      {% elif section == 'catalog' %}
        <li class="breadcrumb-item"><a href="{% url 'catalog' %}">Catalog</a></li>
      {% endif %}
      <li class="breadcrumb-item active" aria-current="page">My Project Roles</li>
    </ol>
  </nav>
{% endblock sub_nav %}

{% block left_sidebar %}
  {% include "access-left-sidebar.html" %}
{% endblock left_sidebar %}

{% block content %}
<div class="container-fluid px-4 my-4">

  <div class="mb-4">
    <h4 class="mb-1 fw-semibold">My Project Roles</h4>
    <p class="text-muted small mb-0">Projects you have access to and your role on each.</p>
  </div>

  {% if project_groups %}
  <div class="table-responsive">
    <table class="table k-table" style="table-layout:fixed;width:100%;">
      <colgroup>
        <col style="width:25%">
        <col style="width:25%">
        <col style="width:15%">
        <col style="width:35%">
      </colgroup>
      <thead>
        <tr>
          <th scope="col">Project</th>
          <th scope="col">Access Group</th>
          <th scope="col">Role</th>
          <th scope="col">Description</th>
        </tr>
      </thead>
      <tbody>
        {% for pg in project_groups %}
          {% for row in pg.rows %}
          <tr>
            {% if forloop.first %}
            <td class="fw-medium align-middle" rowspan="{{ pg.rowspan }}">
              <a href="{% url 'project_overview' pg.project.pk %}">{{ pg.project.name }}</a>
            </td>
            {% endif %}
            <td class="small">
              {% if row.group_label == 'Direct' %}
                <span class="badge rounded-pill" style="background:#dee2e6;color:#212529;">Direct</span>
              {% else %}
                {{ row.group_label }}
              {% endif %}
            </td>
            <td>
              {% if row.role.name == 'Admin' %}
                <span class="badge rounded-pill" style="background:#0079C2;color:#fff;">{{ row.role.name }}</span>
              {% elif row.role.name == 'Editor' %}
                <span class="badge rounded-pill" style="background:#7DA544;color:#fff;">{{ row.role.name }}</span>
              {% elif row.role.name == 'Contributor' %}
                <span class="badge rounded-pill" style="background:#00A3E4;color:#fff;">{{ row.role.name }}</span>
              {% else %}
                <span class="badge rounded-pill" style="background:#626D72;color:#fff;">{{ row.role.name }}</span>
              {% endif %}
            </td>
            <td class="text-muted small">{{ row.role_description }}</td>
          </tr>
          {% endfor %}
        {% endfor %}
      </tbody>
    </table>
  </div>
  {% else %}
  <p class="text-muted small">You have no project roles yet.</p>
  {% endif %}

</div>
{% endblock content %}
```

- [ ] **Step 6: Run full access test suite**

```bash
docker compose exec app python manage.py test pipes.access --settings pipes.settings.local 2>&1 | tail -8
```

Expected: all tests pass.

- [ ] **Step 7: Commit**

```bash
git add pipes/access/views/AccessRoleListView.py \
        pipes/access/templates/access-role-list.html \
        pipes/access/tests/test_views.py
git commit -m "feat: implement My Project Roles view with merged project cells"
```
