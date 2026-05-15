# ConfigRecord Collaborator Access Control — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a collaborator access control UI that lets users manage `AccessGroup`s and grant/revoke scoped roles (Viewer, Contributor, Editor, Admin) on `ConfigRecord`s via a right-sidebar panel and a dedicated group management section.

**Architecture:** No new models — the existing `AccessGroup`, `GroupResourceBinding`, and `UserResourceBinding` models cover all cases. New views in `pipes/access/` handle group CRUD and membership, new HTMX-endpoint views in `pipes/configloader/` handle per-record binding management, and the config editor template gains a right-sidebar Collaborators panel. A shared role-check utility lives in `pipes/access/` and is reused by all new views.

**Tech Stack:** Django 4.x, Django TestCase, HTMX (already loaded in `base.html` at line 274), Alpine.js (line 273), Bootstrap 5, ContentType framework, existing `AccessRole` / `AccessGroup` / `UserResourceBinding` / `GroupResourceBinding` models.

---

## File Map

**New files — `pipes/access/`:**
- `pipes/access/utils.py` — `get_user_role_on_object(user, obj)` and `user_has_role_on_object(user, obj, min_level)` helpers
- `pipes/access/views/AccessGroupListView.py`
- `pipes/access/views/AccessGroupCreateView.py`
- `pipes/access/views/AccessGroupDetailView.py`
- `pipes/access/views/AccessGroupDeleteView.py`
- `pipes/access/views/UserSearchView.py`
- `pipes/access/templates/access-group-list.html`
- `pipes/access/templates/access-group-create.html`
- `pipes/access/templates/access-group-detail.html`
- `pipes/access/templates/access-group-confirm-delete.html`
- `pipes/access/tests/test_access_group_views.py`
- `pipes/access/tests/test_user_search.py`
- `pipes/access/tests/test_utils.py`

**Modified files — `pipes/access/`:**
- `pipes/access/views/__init__.py` — export new views
- `pipes/access/urls.py` — add new routes

**New files — `pipes/configloader/`:**
- `pipes/configloader/views/ConfigRecordAccessGroupAddView.py`
- `pipes/configloader/views/ConfigRecordAccessGroupRevokeView.py`
- `pipes/configloader/views/ConfigRecordAccessUserAddView.py`
- `pipes/configloader/views/ConfigRecordAccessUserRevokeView.py`
- `pipes/configloader/templates/partials/config-record-collaborators.html` — HTMX partial
- `pipes/configloader/tests/test_config_record_access_views.py`

**Modified files — `pipes/configloader/`:**
- `pipes/configloader/views/__init__.py` — export new views
- `pipes/configloader/urls.py` — add four access endpoints
- `pipes/configloader/templates/config-record-create.html` — add right_sidebar block with collaborators panel
- `pipes/configloader/views/ConfigRecordCreateView.py` — add `LoginRequiredMixin`; pass collaborator context on GET
- `pipes/configloader/views/ConfigRecordDeleteView.py` — add `LoginRequiredMixin` + Admin role check

---

## Task 1: Role-check utility in `pipes/access/utils.py`

This utility is used by every new view. Build and test it first.

**Files:**
- Create: `pipes/access/utils.py`
- Create: `pipes/access/tests/__init__.py`
- Create: `pipes/access/tests/test_utils.py`

- [ ] **Step 1: Write the failing tests**

```python
# pipes/access/tests/test_utils.py
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from pipes.access.models import AccessGroup, AccessRole, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import get_user_role_on_object, user_has_role_on_object
from pipes.configloader.models import ConfigRecord


class GetUserRoleTest(TestCase):

    def setUp(self):
        self.viewer_role = AccessRole.objects.create(name='Viewer', level=1)
        self.editor_role = AccessRole.objects.create(name='Editor', level=3)
        self.admin_role = AccessRole.objects.create(name='Admin', level=4)
        self.user = User.objects.create_user(username='u', password='pass')
        self.other = User.objects.create_user(username='o', password='pass')
        # created_by triggers post_save signal which auto-creates Admin binding
        self.record = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.user
        )
        self.ct = ContentType.objects.get_for_model(ConfigRecord)

    def test_returns_none_for_unbound_user(self):
        result = get_user_role_on_object(self.other, self.record)
        self.assertIsNone(result)

    def test_returns_direct_binding_role(self):
        result = get_user_role_on_object(self.user, self.record)
        self.assertEqual(result.name, 'Admin')

    def test_returns_highest_role_when_direct_and_group_both_exist(self):
        # user has direct Viewer binding
        UserResourceBinding.objects.filter(
            user=self.user, content_type=self.ct, object_id=self.record.pk
        ).update(role=self.viewer_role)
        # user also belongs to a group with Editor binding
        group = AccessGroup.objects.create(name='grp', created_by=self.other)
        group.users.add(self.user)
        GroupResourceBinding.objects.create(
            group=group, content_type=self.ct,
            object_id=self.record.pk, role=self.editor_role
        )
        result = get_user_role_on_object(self.user, self.record)
        self.assertEqual(result.name, 'Editor')

    def test_user_has_role_on_object_true_when_meets_min(self):
        self.assertTrue(user_has_role_on_object(self.user, self.record, min_level=4))

    def test_user_has_role_on_object_false_when_below_min(self):
        UserResourceBinding.objects.filter(
            user=self.user, content_type=self.ct, object_id=self.record.pk
        ).update(role=self.viewer_role)
        self.assertFalse(user_has_role_on_object(self.user, self.record, min_level=3))

    def test_user_has_role_on_object_false_for_unbound(self):
        self.assertFalse(user_has_role_on_object(self.other, self.record, min_level=1))
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.access.tests.test_utils --settings pipes.settings.local
```

Expected: `ImportError` or `AttributeError` — `pipes.access.utils` does not exist yet.

- [ ] **Step 3: Create `pipes/access/tests/__init__.py` (empty)**

```python
# pipes/access/tests/__init__.py
```

- [ ] **Step 4: Implement `pipes/access/utils.py`**

```python
from django.contrib.contenttypes.models import ContentType

from pipes.access.models import AccessRole, GroupResourceBinding, UserResourceBinding


def get_user_role_on_object(user, obj):
    """Return the highest AccessRole the user has on obj, or None."""
    ct = ContentType.objects.get_for_model(obj.__class__)

    direct = UserResourceBinding.objects.filter(
        user=user, content_type=ct, object_id=obj.pk
    ).select_related('role').first()

    group_roles = (
        GroupResourceBinding.objects.filter(
            content_type=ct,
            object_id=obj.pk,
            group__users=user,
        )
        .select_related('role')
        .values_list('role__level', 'role__name', 'role__id')
    )

    candidates = []
    if direct:
        candidates.append(direct.role)
    for level, name, pk in group_roles:
        candidates.append(AccessRole(pk=pk, name=name, level=level))

    if not candidates:
        return None
    return max(candidates, key=lambda r: r.level)


def user_has_role_on_object(user, obj, min_level):
    """Return True if the user's effective role level on obj >= min_level."""
    role = get_user_role_on_object(user, obj)
    return role is not None and role.level >= min_level
```

- [ ] **Step 5: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.access.tests.test_utils --settings pipes.settings.local
```

Expected: all 6 tests pass.

- [ ] **Step 6: Commit**

```bash
git add pipes/access/utils.py pipes/access/tests/__init__.py pipes/access/tests/test_utils.py
git commit -m "feat(access): add role-check utilities get_user_role_on_object and user_has_role_on_object"
```

---

## Task 2: User search API endpoint

All new add-member and add-user flows call `GET /access/users/search/?q=`. Build it standalone before the views that depend on it.

**Files:**
- Create: `pipes/access/views/UserSearchView.py`
- Create: `pipes/access/tests/test_user_search.py`
- Modify: `pipes/access/views/__init__.py`
- Modify: `pipes/access/urls.py`

- [ ] **Step 1: Write the failing tests**

```python
# pipes/access/tests/test_user_search.py
import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class UserSearchViewTest(TestCase):

    def setUp(self):
        self.searcher = User.objects.create_user(username='searcher', password='pass')
        User.objects.create_user(username='alice', email='alice@example.com', password='pass')
        User.objects.create_user(username='alicia', email='alicia@example.com', password='pass')
        User.objects.create_user(username='bob', email='bob@example.com', password='pass')

    def _url(self, q=''):
        return reverse('access_user_search') + f'?q={q}'

    def test_unauthenticated_returns_302(self):
        response = self.client.get(self._url('alice'))
        self.assertEqual(response.status_code, 302)

    def test_returns_matching_users_by_username_prefix(self):
        self.client.force_login(self.searcher)
        response = self.client.get(self._url('alic'))
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        usernames = [u['username'] for u in data]
        self.assertIn('alice', usernames)
        self.assertIn('alicia', usernames)
        self.assertNotIn('bob', usernames)

    def test_returns_matching_users_by_email_prefix(self):
        self.client.force_login(self.searcher)
        response = self.client.get(self._url('bob@'))
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        usernames = [u['username'] for u in data]
        self.assertIn('bob', usernames)

    def test_empty_query_returns_empty_list(self):
        self.client.force_login(self.searcher)
        response = self.client.get(self._url(''))
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertEqual(data, [])

    def test_response_contains_id_username_email_fields(self):
        self.client.force_login(self.searcher)
        response = self.client.get(self._url('alice'))
        data = json.loads(response.content)
        self.assertTrue(len(data) > 0)
        self.assertIn('id', data[0])
        self.assertIn('username', data[0])
        self.assertIn('email', data[0])

    def test_returns_at_most_20_results(self):
        self.client.force_login(self.searcher)
        for i in range(25):
            User.objects.create_user(username=f'testuser{i}', password='pass')
        response = self.client.get(self._url('testuser'))
        data = json.loads(response.content)
        self.assertLessEqual(len(data), 20)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.access.tests.test_user_search --settings pipes.settings.local
```

Expected: `NoReverseMatch` — URL not registered yet.

- [ ] **Step 3: Create `pipes/access/views/UserSearchView.py`**

```python
import json

from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.db.models import Q
from django.http import JsonResponse
from django.views import View


class UserSearchView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        q = request.GET.get('q', '').strip()
        if not q:
            return JsonResponse([], safe=False)
        users = (
            User.objects.filter(
                Q(username__istartswith=q) | Q(email__istartswith=q)
            )
            .order_by('username')[:20]
        )
        data = [{'id': u.pk, 'username': u.username, 'email': u.email} for u in users]
        return JsonResponse(data, safe=False)
```

- [ ] **Step 4: Update `pipes/access/views/__init__.py`**

```python
from .AccessRoleListView import AccessRoleListView
from .UserSearchView import UserSearchView

__all__ = ['AccessRoleListView', 'UserSearchView']
```

- [ ] **Step 5: Update `pipes/access/urls.py`**

```python
from django.urls import path
from .views import AccessRoleListView, UserSearchView

urlpatterns = [
    path('access/roles/', AccessRoleListView.as_view(), name='access_role_list'),
    path('access/users/search/', UserSearchView.as_view(), name='access_user_search'),
]
```

- [ ] **Step 6: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.access.tests.test_user_search --settings pipes.settings.local
```

Expected: all 6 tests pass.

- [ ] **Step 7: Commit**

```bash
git add pipes/access/views/UserSearchView.py pipes/access/views/__init__.py pipes/access/urls.py pipes/access/tests/test_user_search.py
git commit -m "feat(access): add user search endpoint GET /access/users/search/"
```

---

## Task 3: AccessGroup CRUD views and templates

Build the full group management section: list, create, detail (with member add/remove via HTMX), and delete.

**Files:**
- Create: `pipes/access/views/AccessGroupListView.py`
- Create: `pipes/access/views/AccessGroupCreateView.py`
- Create: `pipes/access/views/AccessGroupDetailView.py`
- Create: `pipes/access/views/AccessGroupDeleteView.py`
- Create: `pipes/access/templates/access-group-list.html`
- Create: `pipes/access/templates/access-group-create.html`
- Create: `pipes/access/templates/access-group-detail.html`
- Create: `pipes/access/templates/access-group-confirm-delete.html`
- Create: `pipes/access/tests/test_access_group_views.py`
- Modify: `pipes/access/views/__init__.py`
- Modify: `pipes/access/urls.py`

- [ ] **Step 1: Write the failing tests**

```python
# pipes/access/tests/test_access_group_views.py
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupResourceBinding
from pipes.configloader.models import ConfigRecord


class AccessGroupListViewTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.user = User.objects.create_user(username='owner', password='pass')
        self.other = User.objects.create_user(username='other', password='pass')

    def test_unauthenticated_redirects(self):
        response = self.client.get(reverse('access_group_list'))
        self.assertEqual(response.status_code, 302)

    def test_only_shows_groups_created_by_user(self):
        my_group = AccessGroup.objects.create(name='Mine', created_by=self.user)
        AccessGroup.objects.create(name='Theirs', created_by=self.other)
        self.client.force_login(self.user)
        response = self.client.get(reverse('access_group_list'))
        self.assertEqual(response.status_code, 200)
        groups = list(response.context['access_groups'])
        self.assertIn(my_group, groups)
        self.assertNotIn(AccessGroup.objects.get(name='Theirs'), groups)


class AccessGroupCreateViewTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='owner', password='pass')

    def test_get_renders_form(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('access_group_create'))
        self.assertEqual(response.status_code, 200)

    def test_post_creates_group_and_redirects(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('access_group_create'),
            {'name': 'New Group', 'description': 'Desc'},
        )
        self.assertEqual(response.status_code, 302)
        group = AccessGroup.objects.get(name='New Group')
        self.assertEqual(group.created_by, self.user)

    def test_post_missing_name_rerenders_form(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse('access_group_create'), {'name': ''})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'required')


class AccessGroupDetailViewTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.owner = User.objects.create_user(username='owner', password='pass')
        self.member = User.objects.create_user(username='member', password='pass')
        self.outsider = User.objects.create_user(username='outsider', password='pass')
        self.group = AccessGroup.objects.create(name='GRP', created_by=self.owner)

    def test_owner_can_view(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse('access_group_detail', args=[self.group.pk]))
        self.assertEqual(response.status_code, 200)

    def test_outsider_gets_403(self):
        self.client.force_login(self.outsider)
        response = self.client.get(reverse('access_group_detail', args=[self.group.pk]))
        self.assertEqual(response.status_code, 403)

    def test_add_member(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'user_id': self.member.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.member, self.group.users.all())

    def test_add_member_already_in_group_returns_200(self):
        self.group.users.add(self.member)
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'user_id': self.member.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(response.status_code, 200)

    def test_remove_member(self):
        self.group.users.add(self.member)
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse('access_group_member_remove', args=[self.group.pk, self.member.pk]),
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(self.member, self.group.users.all())

    def test_non_owner_cannot_add_member(self):
        self.client.force_login(self.outsider)
        response = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'user_id': self.member.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(response.status_code, 403)


class AccessGroupDeleteViewTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.owner = User.objects.create_user(username='owner', password='pass')
        self.other = User.objects.create_user(username='other', password='pass')
        self.group = AccessGroup.objects.create(name='GRP', created_by=self.owner)

    def test_owner_can_delete_unbound_group(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(AccessGroup.objects.filter(pk=self.group.pk).exists())

    def test_delete_blocked_when_group_has_bindings(self):
        record = ConfigRecord.objects.create(name='cfg', format='TOML', created_by=self.owner)
        role = AccessRole.objects.get(name='Admin')
        ct = ContentType.objects.get_for_model(ConfigRecord)
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=record.pk, role=role
        )
        self.client.force_login(self.owner)
        response = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'bound to')
        self.assertTrue(AccessGroup.objects.filter(pk=self.group.pk).exists())

    def test_non_owner_gets_403(self):
        self.client.force_login(self.other)
        response = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(response.status_code, 403)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.access.tests.test_access_group_views --settings pipes.settings.local
```

Expected: `NoReverseMatch` — URLs not yet registered.

- [ ] **Step 3: Create `pipes/access/views/AccessGroupListView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView

from pipes.access.models import AccessGroup


class AccessGroupListView(LoginRequiredMixin, ListView):
    model = AccessGroup
    template_name = 'access-group-list.html'
    context_object_name = 'access_groups'

    def get_queryset(self):
        return AccessGroup.objects.filter(created_by=self.request.user).prefetch_related('users')
```

- [ ] **Step 4: Create `pipes/access/views/AccessGroupCreateView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views import View

from pipes.access.models import AccessGroup


class AccessGroupCreateView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        return render(request, 'access-group-create.html', {})

    def post(self, request, *args, **kwargs):
        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        if not name:
            return render(request, 'access-group-create.html', {
                'errors': ['Name is required.'],
                'name': name,
                'description': description,
            })
        group = AccessGroup.objects.create(
            name=name,
            description=description or None,
            created_by=request.user,
        )
        return redirect(reverse('access_group_detail', args=[group.pk]))
```

- [ ] **Step 5: Create `pipes/access/views/AccessGroupDetailView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup


class AccessGroupDetailView(LoginRequiredMixin, View):

    def _get_group_or_403(self, request, pk):
        group = get_object_or_404(AccessGroup, pk=pk)
        if group.created_by != request.user:
            return None, HttpResponseForbidden('You do not have permission to manage this group.')
        return group, None

    def get(self, request, pk, *args, **kwargs):
        group, error = self._get_group_or_403(request, pk)
        if error:
            return error
        return render(request, 'access-group-detail.html', {
            'group': group,
            'members': group.users.all().order_by('username'),
        })

    def post_add_member(self, request, pk):
        group, error = self._get_group_or_403(request, pk)
        if error:
            return error
        user_id = request.POST.get('user_id')
        if user_id:
            from django.contrib.auth.models import User
            try:
                user = User.objects.get(pk=user_id)
                group.users.add(user)
            except User.DoesNotExist:
                pass
        return render(request, 'access-group-detail.html', {
            'group': group,
            'members': group.users.all().order_by('username'),
            'htmx_members_only': True,
        })

    def post_remove_member(self, request, pk, uid):
        group, error = self._get_group_or_403(request, pk)
        if error:
            return error
        from django.contrib.auth.models import User
        try:
            user = User.objects.get(pk=uid)
            group.users.remove(user)
        except User.DoesNotExist:
            pass
        return render(request, 'access-group-detail.html', {
            'group': group,
            'members': group.users.all().order_by('username'),
            'htmx_members_only': True,
        })
```

- [ ] **Step 6: Create `pipes/access/views/AccessGroupDeleteView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from pipes.access.models import AccessGroup, GroupResourceBinding


class AccessGroupDeleteView(LoginRequiredMixin, View):

    def post(self, request, pk, *args, **kwargs):
        group = get_object_or_404(AccessGroup, pk=pk)
        if group.created_by != request.user:
            return HttpResponseForbidden('You do not have permission to delete this group.')
        binding_count = GroupResourceBinding.objects.filter(group=group).count()
        if binding_count > 0:
            return render(request, 'access-group-confirm-delete.html', {
                'group': group,
                'binding_count': binding_count,
                'error': f'This group is bound to {binding_count} record(s). Remove all bindings first.',
            })
        group.delete()
        return redirect(reverse('access_group_list'))
```

- [ ] **Step 7: Update `pipes/access/views/__init__.py`**

```python
from .AccessGroupCreateView import AccessGroupCreateView
from .AccessGroupDeleteView import AccessGroupDeleteView
from .AccessGroupDetailView import AccessGroupDetailView
from .AccessGroupListView import AccessGroupListView
from .AccessRoleListView import AccessRoleListView
from .UserSearchView import UserSearchView

__all__ = [
    'AccessRoleListView',
    'AccessGroupListView',
    'AccessGroupCreateView',
    'AccessGroupDetailView',
    'AccessGroupDeleteView',
    'UserSearchView',
]
```

- [ ] **Step 8: Update `pipes/access/urls.py`**

```python
from django.urls import path
from .views import (
    AccessRoleListView,
    AccessGroupListView,
    AccessGroupCreateView,
    AccessGroupDetailView,
    AccessGroupDeleteView,
    UserSearchView,
)
from .views.AccessGroupDetailView import AccessGroupDetailView as _AGDetail


def _add_member(request, pk):
    return _AGDetail().post_add_member(request, pk)


def _remove_member(request, pk, uid):
    return _AGDetail().post_remove_member(request, pk, uid)


urlpatterns = [
    path('access/roles/', AccessRoleListView.as_view(), name='access_role_list'),
    path('access/groups/', AccessGroupListView.as_view(), name='access_group_list'),
    path('access/groups/create/', AccessGroupCreateView.as_view(), name='access_group_create'),
    path('access/groups/<int:pk>/', AccessGroupDetailView.as_view(), name='access_group_detail'),
    path('access/groups/<int:pk>/members/add/', _add_member, name='access_group_member_add'),
    path('access/groups/<int:pk>/members/<int:uid>/remove/', _remove_member, name='access_group_member_remove'),
    path('access/groups/<int:pk>/delete/', AccessGroupDeleteView.as_view(), name='access_group_delete'),
    path('access/users/search/', UserSearchView.as_view(), name='access_user_search'),
]
```

- [ ] **Step 9: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.access.tests.test_access_group_views --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 10: Create `pipes/access/templates/access-group-list.html`**

```html
{% extends "base.html" %}

{% block title %}My Groups | PIPES{% endblock %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'workspace' %}">Workspace</a></li>
      <li class="breadcrumb-item active">My Groups</li>
    </ol>
  </nav>
{% endblock %}

{% block content %}
<div class="container my-4">
  <div class="d-flex justify-content-between align-items-center mb-4">
    <h4 class="fw-semibold mb-0">My Access Groups</h4>
    <a href="{% url 'access_group_create' %}" class="btn btn-sm" style="background-color:#7DA544;color:#fff;">
      <i class="fa-solid fa-plus me-1"></i>New Group
    </a>
  </div>

  {% if access_groups %}
  <table class="table k-table">
    <thead>
      <tr>
        <th>Name</th>
        <th>Description</th>
        <th>Members</th>
        <th>Created</th>
        <th></th>
      </tr>
    </thead>
    <tbody>
      {% for group in access_groups %}
      <tr>
        <td><a href="{% url 'access_group_detail' group.pk %}">{{ group.name }}</a></td>
        <td class="text-muted small">{{ group.description|default:"—" }}</td>
        <td>{{ group.users.count }}</td>
        <td class="small text-muted">{{ group.created_at|date:"Y-m-d" }}</td>
        <td class="text-end">
          <a href="{% url 'access_group_detail' group.pk %}" class="btn btn-outline-secondary btn-sm">Manage</a>
        </td>
      </tr>
      {% endfor %}
    </tbody>
  </table>
  {% else %}
  <p class="text-muted">You haven't created any access groups yet.</p>
  {% endif %}
</div>
{% endblock %}
```

- [ ] **Step 11: Create `pipes/access/templates/access-group-create.html`**

```html
{% extends "base.html" %}

{% block title %}New Group | PIPES{% endblock %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'workspace' %}">Workspace</a></li>
      <li class="breadcrumb-item"><a href="{% url 'access_group_list' %}">My Groups</a></li>
      <li class="breadcrumb-item active">New Group</li>
    </ol>
  </nav>
{% endblock %}

{% block content %}
<div class="container my-4" style="max-width:560px;">
  <h4 class="fw-semibold mb-4">New Access Group</h4>

  {% if errors %}
  <div class="alert alert-danger small">
    {% for e in errors %}<div>{{ e }}</div>{% endfor %}
  </div>
  {% endif %}

  <form method="post">
    {% csrf_token %}
    <div class="mb-3">
      <label for="id_name" class="form-label fw-medium small">Name <span class="text-danger">*</span></label>
      <input type="text" class="form-control" id="id_name" name="name" value="{{ name|default:'' }}" required>
    </div>
    <div class="mb-4">
      <label for="id_description" class="form-label fw-medium small">Description</label>
      <input type="text" class="form-control" id="id_description" name="description" value="{{ description|default:'' }}">
    </div>
    <div class="d-flex gap-2">
      <button type="submit" class="btn btn-sm" style="background-color:#7DA544;color:#fff;">Create Group</button>
      <a href="{% url 'access_group_list' %}" class="btn btn-outline-secondary btn-sm">Cancel</a>
    </div>
  </form>
</div>
{% endblock %}
```

- [ ] **Step 12: Create `pipes/access/templates/access-group-detail.html`**

This template serves both the full page and the HTMX members-list partial (via `htmx_members_only` context variable).

```html
{% extends "base.html" %}
{% load static %}

{% block title %}{{ group.name }} | PIPES{% endblock %}

{% block sub_nav %}
  <nav aria-label="breadcrumb">
    <ol class="breadcrumb mb-0 small">
      <li class="breadcrumb-item"><a href="{% url 'workspace' %}">Workspace</a></li>
      <li class="breadcrumb-item"><a href="{% url 'access_group_list' %}">My Groups</a></li>
      <li class="breadcrumb-item active">{{ group.name }}</li>
    </ol>
  </nav>
{% endblock %}

{% block content %}
<div class="container my-4" style="max-width:720px;">

  <div class="d-flex justify-content-between align-items-center mb-4">
    <h4 class="fw-semibold mb-0">{{ group.name }}</h4>
    <form method="post" action="{% url 'access_group_delete' group.pk %}">
      {% csrf_token %}
      <button type="submit" class="btn btn-outline-danger btn-sm"
              onclick="return confirm('Delete this group?')">
        <i class="fa-solid fa-trash me-1"></i>Delete Group
      </button>
    </form>
  </div>

  {% if group.description %}
  <p class="text-muted small mb-4">{{ group.description }}</p>
  {% endif %}

  <h6 class="fw-semibold mb-2">Members</h6>

  <!-- Members list — HTMX target -->
  <div id="members-list">
    {% include "access-group-detail.html" with htmx_members_only=True only %}
  </div>

  <hr class="my-4">

  <h6 class="fw-semibold mb-2">Add Member</h6>
  <div class="d-flex gap-2 align-items-center" x-data="{ userId: '', userName: '' }">
    <input type="text" class="form-control form-control-sm" style="max-width:280px;"
           placeholder="Search by username or email…"
           x-model="userName"
           hx-get="{% url 'access_user_search' %}"
           hx-trigger="input changed delay:300ms"
           hx-target="#user-search-results"
           hx-include="[name='q']"
           name="q">
    <div id="user-search-results" class="position-relative"></div>
    <form hx-post="{% url 'access_group_member_add' group.pk %}"
          hx-target="#members-list"
          hx-swap="innerHTML">
      {% csrf_token %}
      <input type="hidden" name="user_id" x-bind:value="userId">
      <button type="submit" class="btn btn-sm" style="background-color:#0079C2;color:#fff;"
              :disabled="!userId">Add</button>
    </form>
  </div>
  <small class="text-muted">Type to search, then click a result to select before adding.</small>

  <script>
    document.body.addEventListener('htmx:afterSwap', function(e) {
      if (e.detail.target.id === 'user-search-results') {
        const results = e.detail.target;
        results.querySelectorAll('[data-user-id]').forEach(function(el) {
          el.addEventListener('click', function() {
            document.querySelector('[x-data]').__x.$data.userId = this.dataset.userId;
            document.querySelector('[x-data]').__x.$data.userName = this.dataset.userName;
            results.innerHTML = '';
          });
        });
      }
    });
  </script>
</div>
{% endblock %}

{% block right_sidebar %}
{% endblock %}
```

Add a separate partial template `pipes/access/templates/access-group-members-partial.html` for the HTMX swap target:

```html
{# pipes/access/templates/access-group-members-partial.html #}
{% if members %}
<table class="table table-sm k-table">
  <thead>
    <tr><th>Username</th><th>Email</th><th></th></tr>
  </thead>
  <tbody>
    {% for member in members %}
    <tr>
      <td>{{ member.username }}</td>
      <td class="text-muted small">{{ member.email }}</td>
      <td class="text-end">
        <form hx-post="{% url 'access_group_member_remove' group.pk member.pk %}"
              hx-target="#members-list"
              hx-swap="innerHTML">
          {% csrf_token %}
          <button type="submit" class="btn btn-outline-danger btn-sm py-0 px-2">
            <i class="fa-solid fa-xmark"></i>
          </button>
        </form>
      </td>
    </tr>
    {% endfor %}
  </tbody>
</table>
{% else %}
<p class="text-muted small">No members yet.</p>
{% endif %}
```

Update `AccessGroupDetailView.post_add_member` and `post_remove_member` to render `access-group-members-partial.html` instead of the full page when the `HX-Request` header is present:

```python
# In post_add_member and post_remove_member, replace:
#   return render(request, 'access-group-detail.html', {..., 'htmx_members_only': True})
# with:
    if request.headers.get('HX-Request'):
        return render(request, 'access-group-members-partial.html', {
            'group': group,
            'members': group.users.all().order_by('username'),
        })
    return render(request, 'access-group-detail.html', {
        'group': group,
        'members': group.users.all().order_by('username'),
    })
```

Also update `AccessGroupDetailView.get` to pass `members` and use the partial template inline via an include:

```python
def get(self, request, pk, *args, **kwargs):
    group, error = self._get_group_or_403(request, pk)
    if error:
        return error
    return render(request, 'access-group-detail.html', {
        'group': group,
        'members': group.users.all().order_by('username'),
    })
```

And update `access-group-detail.html` members section to use the partial directly:

```html
<!-- Replace the members-list div with: -->
<div id="members-list">
  {% include "access-group-members-partial.html" %}
</div>
```

- [ ] **Step 13: Create `pipes/access/templates/access-group-confirm-delete.html`**

```html
{% extends "base.html" %}

{% block title %}Delete Group | PIPES{% endblock %}

{% block content %}
<div class="container my-4" style="max-width:560px;">
  <h4 class="fw-semibold mb-3">Cannot Delete "{{ group.name }}"</h4>
  <div class="alert alert-danger small">{{ error }}</div>
  <a href="{% url 'access_group_detail' group.pk %}" class="btn btn-outline-secondary btn-sm">Back to Group</a>
</div>
{% endblock %}
```

- [ ] **Step 14: Add user search result rendering**

The `UserSearchView` returns JSON. Alpine.js renders the dropdown results. Update `access-group-detail.html` to include an HTMX-triggered search that renders a list. Use a dedicated partial for the dropdown:

Create `pipes/access/templates/access-user-search-results.html`:

```html
{# Rendered by UserSearchView when Accept: text/html — update UserSearchView to detect #}
{% if users %}
<div class="border rounded bg-white shadow-sm" style="position:absolute;z-index:100;min-width:260px;">
  {% for u in users %}
  <div class="px-3 py-2 small border-bottom" style="cursor:pointer;"
       data-user-id="{{ u.id }}" data-user-name="{{ u.username }}"
       onclick="selectUser({{ u.id }}, '{{ u.username|escapejs }}')">
    <strong>{{ u.username }}</strong>
    {% if u.email %}<span class="text-muted ms-2">{{ u.email }}</span>{% endif %}
  </div>
  {% endfor %}
</div>
{% endif %}
```

Since HTMX renders HTML and `UserSearchView` currently returns JSON, add an HTML rendering path to `UserSearchView`:

```python
# pipes/access/views/UserSearchView.py
import json

from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render
from django.views import View


class UserSearchView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        q = request.GET.get('q', '').strip()
        if not q:
            if request.headers.get('HX-Request'):
                return render(request, 'access-user-search-results.html', {'users': []})
            return JsonResponse([], safe=False)
        users = (
            User.objects.filter(
                Q(username__istartswith=q) | Q(email__istartswith=q)
            )
            .order_by('username')[:20]
        )
        if request.headers.get('HX-Request'):
            return render(request, 'access-user-search-results.html', {'users': users})
        data = [{'id': u.pk, 'username': u.username, 'email': u.email} for u in users]
        return JsonResponse(data, safe=False)
```

Update `access-group-detail.html` add-member section to use HTMX for the search dropdown:

```html
<h6 class="fw-semibold mb-2">Add Member</h6>
<div x-data="{ userId: '' }">
  <div class="d-flex gap-2 align-items-start">
    <div class="position-relative">
      <input type="text" class="form-control form-control-sm" style="width:280px;"
             placeholder="Search by username or email…"
             name="q"
             hx-get="{% url 'access_user_search' %}"
             hx-trigger="input changed delay:300ms"
             hx-target="#user-search-results"
             hx-include="[name='q']">
      <div id="user-search-results"></div>
    </div>
    <form hx-post="{% url 'access_group_member_add' group.pk %}"
          hx-target="#members-list"
          hx-swap="innerHTML">
      {% csrf_token %}
      <input type="hidden" name="user_id" id="selected-user-id" x-bind:value="userId">
      <button type="submit" class="btn btn-sm" style="background-color:#0079C2;color:#fff;"
              x-bind:disabled="!userId">Add</button>
    </form>
  </div>
  <small class="text-muted">Click a result to select, then click Add.</small>
</div>
<script>
  function selectUser(id, name) {
    document.getElementById('selected-user-id').value = id;
    // Update Alpine data
    const el = document.querySelector('[x-data]');
    if (el && el._x_dataStack) { el._x_dataStack[0].userId = id; }
    document.getElementById('user-search-results').innerHTML = '<small class="text-success ms-1">Selected: ' + name + '</small>';
  }
</script>
```

- [ ] **Step 15: Run all access tests**

```bash
docker compose exec app python manage.py test pipes.access --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 16: Commit**

```bash
git add pipes/access/
git commit -m "feat(access): add AccessGroup CRUD views and templates"
```

---

## Task 4: Per-record collaborators panel — backend views

Build the four HTMX endpoint views for binding/revoking on a `ConfigRecord`.

**Files:**
- Create: `pipes/configloader/views/ConfigRecordAccessGroupAddView.py`
- Create: `pipes/configloader/views/ConfigRecordAccessGroupRevokeView.py`
- Create: `pipes/configloader/views/ConfigRecordAccessUserAddView.py`
- Create: `pipes/configloader/views/ConfigRecordAccessUserRevokeView.py`
- Create: `pipes/configloader/tests/test_config_record_access_views.py`
- Modify: `pipes/configloader/views/__init__.py`
- Modify: `pipes/configloader/urls.py`

- [ ] **Step 1: Write the failing tests**

```python
# pipes/configloader/tests/test_config_record_access_views.py
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupResourceBinding, UserResourceBinding
from pipes.configloader.models import ConfigRecord


def _make_roles():
    viewer, _ = AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
    editor, _ = AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3})
    admin, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
    return viewer, editor, admin


class ConfigRecordAccessGroupAddViewTest(TestCase):

    def setUp(self):
        self.viewer_role, self.editor_role, self.admin_role = _make_roles()
        self.admin_user = User.objects.create_user(username='admin', password='pass')
        self.viewer_user = User.objects.create_user(username='viewer', password='pass')
        self.record = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.admin_user
        )
        self.group = AccessGroup.objects.create(name='GRP', created_by=self.admin_user)

    def _url(self):
        return reverse('config_record_access_group_add', args=[self.record.pk])

    def test_non_admin_gets_403(self):
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.filter(
            user=self.viewer_user, content_type=ct, object_id=self.record.pk
        ).delete()
        UserResourceBinding.objects.get_or_create(
            user=self.viewer_user, content_type=ct, object_id=self.record.pk,
            defaults={'role': self.viewer_role}
        )
        self.client.force_login(self.viewer_user)
        response = self.client.post(
            self._url(),
            {'group_id': self.group.pk, 'role_id': self.viewer_role.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_can_add_group_binding(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(
            self._url(),
            {'group_id': self.group.pk, 'role_id': self.viewer_role.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(response.status_code, 200)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        self.assertTrue(
            GroupResourceBinding.objects.filter(
                group=self.group, content_type=ct, object_id=self.record.pk
            ).exists()
        )

    def test_duplicate_group_binding_returns_200_with_error(self):
        ct = ContentType.objects.get_for_model(ConfigRecord)
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.record.pk, role=self.viewer_role
        )
        self.client.force_login(self.admin_user)
        response = self.client.post(
            self._url(),
            {'group_id': self.group.pk, 'role_id': self.viewer_role.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'already has access')


class ConfigRecordAccessGroupRevokeViewTest(TestCase):

    def setUp(self):
        self.viewer_role, self.editor_role, self.admin_role = _make_roles()
        self.admin_user = User.objects.create_user(username='admin', password='pass')
        self.record = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.admin_user
        )
        self.group = AccessGroup.objects.create(name='GRP', created_by=self.admin_user)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        self.binding = GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.record.pk, role=self.viewer_role
        )

    def _url(self):
        return reverse('config_record_access_group_revoke', args=[self.record.pk, self.group.pk])

    def test_admin_can_revoke_group_binding(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(self._url(), HTTP_HX_REQUEST='true')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(GroupResourceBinding.objects.filter(pk=self.binding.pk).exists())

    def test_cannot_revoke_last_admin(self):
        # admin_user's direct binding is the only Admin — try revoking a group Admin binding
        # when it would be the last admin path
        ct = ContentType.objects.get_for_model(ConfigRecord)
        # Remove the existing viewer-role group binding; create an Admin group binding
        self.binding.delete()
        admin_grp = AccessGroup.objects.create(name='AdminGrp', created_by=self.admin_user)
        admin_grp.users.add(self.admin_user)
        admin_binding = GroupResourceBinding.objects.create(
            group=admin_grp, content_type=ct, object_id=self.record.pk, role=self.admin_role
        )
        # Now revoke the direct Admin binding first to make the group binding the last admin
        UserResourceBinding.objects.filter(
            user=self.admin_user, content_type=ct, object_id=self.record.pk
        ).update(role=self.viewer_role)
        # Revoking admin_grp's Admin binding should be blocked
        url = reverse('config_record_access_group_revoke', args=[self.record.pk, admin_grp.pk])
        self.client.force_login(self.admin_user)
        response = self.client.post(url, HTTP_HX_REQUEST='true')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'at least one Admin')
        self.assertTrue(GroupResourceBinding.objects.filter(pk=admin_binding.pk).exists())


class ConfigRecordAccessUserAddViewTest(TestCase):

    def setUp(self):
        self.viewer_role, self.editor_role, self.admin_role = _make_roles()
        self.admin_user = User.objects.create_user(username='admin', password='pass')
        self.new_user = User.objects.create_user(username='newuser', password='pass')
        self.record = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.admin_user
        )

    def _url(self):
        return reverse('config_record_access_user_add', args=[self.record.pk])

    def test_admin_can_add_user_binding(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(
            self._url(),
            {'user_id': self.new_user.pk, 'role_id': self.viewer_role.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(response.status_code, 200)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        self.assertTrue(
            UserResourceBinding.objects.filter(
                user=self.new_user, content_type=ct, object_id=self.record.pk
            ).exists()
        )

    def test_non_admin_gets_403(self):
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.get_or_create(
            user=self.new_user, content_type=ct, object_id=self.record.pk,
            defaults={'role': self.viewer_role}
        )
        self.client.force_login(self.new_user)
        response = self.client.post(
            self._url(),
            {'user_id': self.new_user.pk, 'role_id': self.viewer_role.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(response.status_code, 403)

    def test_duplicate_user_binding_returns_200_with_error(self):
        ct = ContentType.objects.get_for_model(ConfigRecord)
        # new_user already has a binding
        UserResourceBinding.objects.get_or_create(
            user=self.new_user, content_type=ct, object_id=self.record.pk,
            defaults={'role': self.viewer_role}
        )
        self.client.force_login(self.admin_user)
        response = self.client.post(
            self._url(),
            {'user_id': self.new_user.pk, 'role_id': self.viewer_role.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'already has access')


class ConfigRecordAccessUserRevokeViewTest(TestCase):

    def setUp(self):
        self.viewer_role, self.editor_role, self.admin_role = _make_roles()
        self.admin_user = User.objects.create_user(username='admin', password='pass')
        self.collab = User.objects.create_user(username='collab', password='pass')
        self.record = ConfigRecord.objects.create(
            name='cfg', format='TOML', created_by=self.admin_user
        )
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.get_or_create(
            user=self.collab, content_type=ct, object_id=self.record.pk,
            defaults={'role': self.viewer_role}
        )

    def _url(self):
        return reverse('config_record_access_user_revoke', args=[self.record.pk, self.collab.pk])

    def test_admin_can_revoke_collaborator(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(self._url(), HTTP_HX_REQUEST='true')
        self.assertEqual(response.status_code, 200)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        self.assertFalse(
            UserResourceBinding.objects.filter(
                user=self.collab, content_type=ct, object_id=self.record.pk
            ).exists()
        )

    def test_cannot_revoke_creator_binding(self):
        url = reverse('config_record_access_user_revoke', args=[self.record.pk, self.admin_user.pk])
        self.client.force_login(self.admin_user)
        response = self.client.post(url, HTTP_HX_REQUEST='true')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "creator")

    def test_cannot_revoke_last_admin(self):
        # Temporarily downgrade collab to Admin so admin_user is sole Admin,
        # then try to revoke admin_user's binding
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.filter(
            user=self.collab, content_type=ct, object_id=self.record.pk
        ).update(role=self.admin_role)
        # Revoke collab's Admin — should pass (admin_user still has Admin)
        self.client.force_login(self.admin_user)
        response = self.client.post(self._url(), HTTP_HX_REQUEST='true')
        self.assertEqual(response.status_code, 200)
        # Now admin_user is the sole Admin — revoking their own binding should fail
        url2 = reverse('config_record_access_user_revoke', args=[self.record.pk, self.admin_user.pk])
        response2 = self.client.post(url2, HTTP_HX_REQUEST='true')
        self.assertContains(response2, 'at least one Admin')
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.configloader.tests.test_config_record_access_views --settings pipes.settings.local
```

Expected: `NoReverseMatch` — URLs not yet registered.

- [ ] **Step 3: Create `pipes/configloader/views/ConfigRecordAccessGroupAddView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, AccessRole, GroupResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.configloader.models import ConfigRecord


def _render_collaborators_partial(request, record):
    ct = ContentType.objects.get_for_model(ConfigRecord)
    from pipes.access.models import UserResourceBinding
    group_bindings = GroupResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk
    ).select_related('group', 'role')
    user_bindings = UserResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk
    ).select_related('user', 'role')
    roles = AccessRole.objects.all().order_by('level')
    user_groups = AccessGroup.objects.filter(created_by=request.user)
    is_admin = user_has_role_on_object(request.user, record, min_level=4)
    return render(request, 'partials/config-record-collaborators.html', {
        'record': record,
        'group_bindings': group_bindings,
        'user_bindings': user_bindings,
        'roles': roles,
        'user_groups': user_groups,
        'is_admin': is_admin,
        'creator': record.created_by,
    })


class ConfigRecordAccessGroupAddView(LoginRequiredMixin, View):

    def post(self, request, pk, *args, **kwargs):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not user_has_role_on_object(request.user, record, min_level=4):
            return HttpResponseForbidden('Admin role required.')
        group_id = request.POST.get('group_id')
        role_id = request.POST.get('role_id')
        group = get_object_or_404(AccessGroup, pk=group_id)
        role = get_object_or_404(AccessRole, pk=role_id)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        _, created = GroupResourceBinding.objects.get_or_create(
            group=group, content_type=ct, object_id=record.pk,
            defaults={'role': role},
        )
        error = None if created else f'"{group.name}" already has access to this record.'
        response = _render_collaborators_partial(request, record)
        if error:
            response['HX-Trigger'] = 'collaboratorError'
            # Inject error into context by re-rendering with error
            ct = ContentType.objects.get_for_model(ConfigRecord)
            from pipes.access.models import UserResourceBinding
            group_bindings = GroupResourceBinding.objects.filter(
                content_type=ct, object_id=record.pk
            ).select_related('group', 'role')
            user_bindings = UserResourceBinding.objects.filter(
                content_type=ct, object_id=record.pk
            ).select_related('user', 'role')
            roles = AccessRole.objects.all().order_by('level')
            user_groups = AccessGroup.objects.filter(created_by=request.user)
            return render(request, 'partials/config-record-collaborators.html', {
                'record': record,
                'group_bindings': group_bindings,
                'user_bindings': user_bindings,
                'roles': roles,
                'user_groups': user_groups,
                'is_admin': True,
                'creator': record.created_by,
                'error': error,
            })
        return response
```

- [ ] **Step 4: Create `pipes/configloader/views/ConfigRecordAccessGroupRevokeView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, AccessRole, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.configloader.models import ConfigRecord
from pipes.configloader.views.ConfigRecordAccessGroupAddView import _render_collaborators_partial


def _last_admin_check(record, exclude_grb_pk=None, exclude_urb_pk=None):
    """Return True if at least one Admin binding remains after removal."""
    ct = ContentType.objects.get_for_model(ConfigRecord)
    urb_qs = UserResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk, role__level__gte=4
    )
    if exclude_urb_pk:
        urb_qs = urb_qs.exclude(pk=exclude_urb_pk)
    grb_qs = GroupResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk, role__level__gte=4
    )
    if exclude_grb_pk:
        grb_qs = grb_qs.exclude(pk=exclude_grb_pk)
    return urb_qs.exists() or grb_qs.exists()


class ConfigRecordAccessGroupRevokeView(LoginRequiredMixin, View):

    def post(self, request, pk, gid, *args, **kwargs):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not user_has_role_on_object(request.user, record, min_level=4):
            return HttpResponseForbidden('Admin role required.')
        group = get_object_or_404(AccessGroup, pk=gid)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        binding = GroupResourceBinding.objects.filter(
            group=group, content_type=ct, object_id=record.pk
        ).first()
        error = None
        if binding:
            if not _last_admin_check(record, exclude_grb_pk=binding.pk):
                error = 'Cannot revoke: at least one Admin must remain on this record.'
            else:
                binding.delete()
        if error:
            return _render_collaborators_partial_with_error(request, record, error)
        return _render_collaborators_partial(request, record)


def _render_collaborators_partial_with_error(request, record, error):
    ct = ContentType.objects.get_for_model(ConfigRecord)
    group_bindings = GroupResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk
    ).select_related('group', 'role')
    user_bindings = UserResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk
    ).select_related('user', 'role')
    roles = AccessRole.objects.all().order_by('level')
    user_groups = AccessGroup.objects.filter(created_by=request.user)
    return render(request, 'partials/config-record-collaborators.html', {
        'record': record,
        'group_bindings': group_bindings,
        'user_bindings': user_bindings,
        'roles': roles,
        'user_groups': user_groups,
        'is_admin': True,
        'creator': record.created_by,
        'error': error,
    })
```

- [ ] **Step 5: Create `pipes/configloader/views/ConfigRecordAccessUserAddView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.configloader.models import ConfigRecord
from pipes.configloader.views.ConfigRecordAccessGroupAddView import _render_collaborators_partial
from pipes.configloader.views.ConfigRecordAccessGroupRevokeView import _render_collaborators_partial_with_error


class ConfigRecordAccessUserAddView(LoginRequiredMixin, View):

    def post(self, request, pk, *args, **kwargs):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not user_has_role_on_object(request.user, record, min_level=4):
            return HttpResponseForbidden('Admin role required.')
        user_id = request.POST.get('user_id')
        role_id = request.POST.get('role_id')
        target_user = get_object_or_404(User, pk=user_id)
        role = get_object_or_404(AccessRole, pk=role_id)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        _, created = UserResourceBinding.objects.get_or_create(
            user=target_user, content_type=ct, object_id=record.pk,
            defaults={'role': role},
        )
        if not created:
            error = f'"{target_user.username}" already has access to this record.'
            return _render_collaborators_partial_with_error(request, record, error)
        return _render_collaborators_partial(request, record)
```

- [ ] **Step 6: Create `pipes/configloader/views/ConfigRecordAccessUserRevokeView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.configloader.models import ConfigRecord
from pipes.configloader.views.ConfigRecordAccessGroupAddView import _render_collaborators_partial
from pipes.configloader.views.ConfigRecordAccessGroupRevokeView import (
    _last_admin_check,
    _render_collaborators_partial_with_error,
)


class ConfigRecordAccessUserRevokeView(LoginRequiredMixin, View):

    def post(self, request, pk, uid, *args, **kwargs):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not user_has_role_on_object(request.user, record, min_level=4):
            return HttpResponseForbidden('Admin role required.')
        target_user = get_object_or_404(User, pk=uid)
        if target_user == record.created_by:
            error = "The record creator's binding cannot be revoked."
            return _render_collaborators_partial_with_error(request, record, error)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        binding = UserResourceBinding.objects.filter(
            user=target_user, content_type=ct, object_id=record.pk
        ).first()
        if binding:
            if not _last_admin_check(record, exclude_urb_pk=binding.pk):
                error = 'Cannot revoke: at least one Admin must remain on this record.'
                return _render_collaborators_partial_with_error(request, record, error)
            binding.delete()
        return _render_collaborators_partial(request, record)
```

- [ ] **Step 7: Update `pipes/configloader/views/__init__.py`**

```python
from .ConfigRecordAccessGroupAddView import ConfigRecordAccessGroupAddView
from .ConfigRecordAccessGroupRevokeView import ConfigRecordAccessGroupRevokeView
from .ConfigRecordAccessUserAddView import ConfigRecordAccessUserAddView
from .ConfigRecordAccessUserRevokeView import ConfigRecordAccessUserRevokeView
from .ConfigRecordCreateView import ConfigRecordCreateView
from .ConfigRecordDeleteView import ConfigRecordDeleteView
from .ConfigRecordListView import ConfigRecordListView

__all__ = [
    'ConfigRecordListView',
    'ConfigRecordCreateView',
    'ConfigRecordDeleteView',
    'ConfigRecordAccessGroupAddView',
    'ConfigRecordAccessGroupRevokeView',
    'ConfigRecordAccessUserAddView',
    'ConfigRecordAccessUserRevokeView',
]
```

- [ ] **Step 8: Update `pipes/configloader/urls.py`**

```python
from django.urls import path
from .apis import ConfigSubmitAPI, ConfigValidateAPI
from .views import (
    ConfigRecordAccessGroupAddView,
    ConfigRecordAccessGroupRevokeView,
    ConfigRecordAccessUserAddView,
    ConfigRecordAccessUserRevokeView,
    ConfigRecordCreateView,
    ConfigRecordDeleteView,
    ConfigRecordListView,
)

apipatterns = [
    path('api/config/validate/', ConfigValidateAPI.as_view(), name='config_validate_api'),
    path('api/config/submit/', ConfigSubmitAPI.as_view(), name='config_submit_api'),
]

urlpatterns = [
    path('workspace/configs/', ConfigRecordListView.as_view(), name='config_record_list'),
    path('workspace/configs/create/', ConfigRecordCreateView.as_view(), name='config_record_create'),
    path('workspace/configs/<int:pk>/delete/', ConfigRecordDeleteView.as_view(), name='config_record_delete'),
    path('workspace/configs/<int:pk>/access/group/add/', ConfigRecordAccessGroupAddView.as_view(), name='config_record_access_group_add'),
    path('workspace/configs/<int:pk>/access/group/<int:gid>/revoke/', ConfigRecordAccessGroupRevokeView.as_view(), name='config_record_access_group_revoke'),
    path('workspace/configs/<int:pk>/access/user/add/', ConfigRecordAccessUserAddView.as_view(), name='config_record_access_user_add'),
    path('workspace/configs/<int:pk>/access/user/<int:uid>/revoke/', ConfigRecordAccessUserRevokeView.as_view(), name='config_record_access_user_revoke'),
] + apipatterns
```

- [ ] **Step 9: Run tests to verify they pass**

```bash
docker compose exec app python manage.py test pipes.configloader.tests.test_config_record_access_views --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 10: Commit**

```bash
git add pipes/configloader/views/ConfigRecordAccessGroupAddView.py \
        pipes/configloader/views/ConfigRecordAccessGroupRevokeView.py \
        pipes/configloader/views/ConfigRecordAccessUserAddView.py \
        pipes/configloader/views/ConfigRecordAccessUserRevokeView.py \
        pipes/configloader/views/__init__.py \
        pipes/configloader/urls.py \
        pipes/configloader/tests/test_config_record_access_views.py
git commit -m "feat(configloader): add per-record access binding/revoke HTMX views"
```

---

## Task 5: Collaborators partial template and right-sidebar panel

Build the HTML partial rendered by all four access views, and wire it into the config editor's right sidebar.

**Files:**
- Create: `pipes/configloader/templates/partials/` (directory)
- Create: `pipes/configloader/templates/partials/config-record-collaborators.html`
- Modify: `pipes/configloader/templates/config-record-create.html` — add `{% block right_sidebar %}`
- Modify: `pipes/configloader/views/ConfigRecordCreateView.py` — add `LoginRequiredMixin`; pass collaborator context on GET

- [ ] **Step 1: Create `pipes/configloader/templates/partials/config-record-collaborators.html`**

This partial is both the initial render (embedded via `{% include %}`) and the HTMX swap target (`id="collaborators-panel-body"`).

```html
{# pipes/configloader/templates/partials/config-record-collaborators.html #}
<div id="collaborators-panel-body">

  {% if error %}
  <div class="alert alert-danger py-2 px-3 small mb-3">{{ error }}</div>
  {% endif %}

  <h6 class="small fw-semibold text-uppercase text-muted mb-2">Groups</h6>
  {% if group_bindings %}
  <ul class="list-unstyled mb-3">
    {% for binding in group_bindings %}
    <li class="d-flex justify-content-between align-items-center mb-1 small">
      <span>{{ binding.group.name }}</span>
      <span class="d-flex align-items-center gap-2">
        <span class="badge" style="background-color:#626D72;font-size:0.65rem;">{{ binding.role.name }}</span>
        {% if is_admin %}
        <form hx-post="{% url 'config_record_access_group_revoke' record.pk binding.group.pk %}"
              hx-target="#collaborators-panel-body"
              hx-swap="outerHTML">
          {% csrf_token %}
          <button type="submit" class="btn btn-link btn-sm text-danger p-0"
                  title="Revoke access">
            <i class="fa-solid fa-xmark"></i>
          </button>
        </form>
        {% endif %}
      </span>
    </li>
    {% endfor %}
  </ul>
  {% else %}
  <p class="text-muted small mb-3">No groups.</p>
  {% endif %}

  <h6 class="small fw-semibold text-uppercase text-muted mb-2">Users</h6>
  {% if user_bindings %}
  <ul class="list-unstyled mb-3">
    {% for binding in user_bindings %}
    <li class="d-flex justify-content-between align-items-center mb-1 small">
      <span>{{ binding.user.username }}</span>
      <span class="d-flex align-items-center gap-2">
        <span class="badge" style="background-color:#626D72;font-size:0.65rem;">{{ binding.role.name }}</span>
        {% if is_admin and binding.user != creator %}
        <form hx-post="{% url 'config_record_access_user_revoke' record.pk binding.user.pk %}"
              hx-target="#collaborators-panel-body"
              hx-swap="outerHTML">
          {% csrf_token %}
          <button type="submit" class="btn btn-link btn-sm text-danger p-0"
                  title="Revoke access">
            <i class="fa-solid fa-xmark"></i>
          </button>
        </form>
        {% elif binding.user == creator %}
        <span class="text-muted" style="font-size:0.65rem;">creator</span>
        {% endif %}
      </span>
    </li>
    {% endfor %}
  </ul>
  {% else %}
  <p class="text-muted small mb-3">No individual users.</p>
  {% endif %}

  {% if is_admin %}
  <hr class="my-2">

  <h6 class="small fw-semibold text-uppercase text-muted mb-2">Add a Group</h6>
  <form hx-post="{% url 'config_record_access_group_add' record.pk %}"
        hx-target="#collaborators-panel-body"
        hx-swap="outerHTML"
        class="mb-3">
    {% csrf_token %}
    <select name="group_id" class="form-select form-select-sm mb-2">
      <option value="">— Select group —</option>
      {% for group in user_groups %}
      <option value="{{ group.pk }}">{{ group.name }}</option>
      {% endfor %}
    </select>
    <select name="role_id" class="form-select form-select-sm mb-2">
      {% for role in roles %}
      <option value="{{ role.pk }}">{{ role.name }}</option>
      {% endfor %}
    </select>
    <button type="submit" class="btn btn-sm w-100" style="background-color:#0079C2;color:#fff;">
      Grant Group Access
    </button>
  </form>

  <h6 class="small fw-semibold text-uppercase text-muted mb-2">Add a User</h6>
  <div x-data="{ userId: '' }" class="mb-3">
    <div class="position-relative mb-2">
      <input type="text" class="form-control form-control-sm"
             placeholder="Search username or email…"
             name="q"
             hx-get="{% url 'access_user_search' %}"
             hx-trigger="input changed delay:300ms"
             hx-target="#collab-user-search-results"
             hx-include="[name='q']">
      <div id="collab-user-search-results" class="position-absolute w-100" style="z-index:200;top:100%;"></div>
    </div>
    <form hx-post="{% url 'config_record_access_user_add' record.pk %}"
          hx-target="#collaborators-panel-body"
          hx-swap="outerHTML">
      {% csrf_token %}
      <input type="hidden" name="user_id" id="collab-selected-user-id" x-bind:value="userId">
      <select name="role_id" class="form-select form-select-sm mb-2">
        {% for role in roles %}
        <option value="{{ role.pk }}">{{ role.name }}</option>
        {% endfor %}
      </select>
      <button type="submit" class="btn btn-sm w-100" style="background-color:#0079C2;color:#fff;"
              x-bind:disabled="!userId">
        Grant User Access
      </button>
    </form>
  </div>

  <script>
    function selectCollabUser(id, name) {
      document.getElementById('collab-selected-user-id').value = id;
      const el = document.querySelector('[x-data]');
      if (el && el._x_dataStack) { el._x_dataStack[0].userId = id; }
      document.getElementById('collab-user-search-results').innerHTML =
        '<small class="text-success px-1">Selected: ' + name + '</small>';
    }
  </script>
  {% endif %}

  <hr class="my-2">
  <a href="{% url 'access_group_list' %}" class="small text-muted">
    <i class="fa-solid fa-arrow-right me-1"></i>Manage your groups
  </a>

</div>
```

Update `UserSearchView` to render `access-user-search-results.html` with a `selectCollabUser` onclick (the same template renders in both the group detail page and the collaborators panel, so make the JS callback name a parameter or use a data attribute):

Replace the `onclick` in `access-user-search-results.html` with a data-attribute approach:

```html
{# pipes/access/templates/access-user-search-results.html #}
{% if users %}
<div class="border rounded bg-white shadow-sm" style="min-width:200px;">
  {% for u in users %}
  <div class="px-3 py-2 small border-bottom"
       style="cursor:pointer;"
       data-user-id="{{ u.pk }}"
       data-user-name="{{ u.username }}"
       onclick="
         var cb = this.closest('[data-user-select-callback]');
         if (cb) { window[cb.dataset.userSelectCallback]({{ u.pk }}, '{{ u.username|escapejs }}'); }
         else if (window.selectUser) { selectUser({{ u.pk }}, '{{ u.username|escapejs }}'); }
         else if (window.selectCollabUser) { selectCollabUser({{ u.pk }}, '{{ u.username|escapejs }}'); }
       ">
    <strong>{{ u.username }}</strong>
    {% if u.email %}<span class="text-muted ms-2">{{ u.email }}</span>{% endif %}
  </div>
  {% endfor %}
</div>
{% endif %}
```

- [ ] **Step 2: Update `pipes/configloader/views/ConfigRecordCreateView.py`**

Add `LoginRequiredMixin` and pass collaborator context on GET for existing records:

```python
# Add to imports at top of file:
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType

from pipes.access.models import AccessGroup, AccessRole, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object

# Change class definition:
class ConfigRecordCreateView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        ctx = {'right_sidebar_expanded': True}
        record_id = request.GET.get('id')
        if record_id:
            try:
                record = ConfigRecord.objects.get(pk=record_id)
                ctx.update({
                    'record': record,
                    'name': record.name,
                    'fmt': record.format,
                    'content': record.data or '',
                })
                ctx.update(_collaborators_context(request, record))
            except ConfigRecord.DoesNotExist:
                pass
        return render(request, 'config-record-create.html', ctx)
```

Add helper function just before the class:

```python
def _collaborators_context(request, record):
    ct = ContentType.objects.get_for_model(ConfigRecord)
    group_bindings = GroupResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk
    ).select_related('group', 'role')
    user_bindings = UserResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk
    ).select_related('user', 'role')
    return {
        'group_bindings': group_bindings,
        'user_bindings': user_bindings,
        'roles': AccessRole.objects.all().order_by('level'),
        'user_groups': AccessGroup.objects.filter(created_by=request.user),
        'is_admin': user_has_role_on_object(request.user, record, min_level=4),
        'creator': record.created_by,
    }
```

- [ ] **Step 3: Update `pipes/configloader/views/ConfigRecordDeleteView.py`**

Add `LoginRequiredMixin` and Admin role check:

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib import messages
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.configloader.models import ConfigRecord


class ConfigRecordDeleteView(LoginRequiredMixin, View):

    def post(self, request, pk, *args, **kwargs):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not user_has_role_on_object(request.user, record, min_level=4):
            return HttpResponseForbidden('Admin role required to delete this record.')
        if record.status == ConfigRecord.Status.SUBMITTED:
            messages.error(request, f'Config record "{record.name}" cannot be deleted because it has been submitted.')
            return redirect(f"{reverse('config_record_create')}?id={pk}")
        name = record.name
        record.delete()
        messages.success(request, f'Config record "{name}" was deleted.')
        return redirect(reverse('config_record_list'))
```

- [ ] **Step 4: Add `{% block right_sidebar %}` to `config-record-create.html`**

After the closing `{% endblock content %}` tag, add:

```html
{% block right_sidebar %}
{% if record %}
<div class="p-3">
  <h6 class="fw-semibold mb-3"><i class="fa-solid fa-users me-2"></i>Collaborators</h6>
  {% include "partials/config-record-collaborators.html" %}
</div>
{% else %}
<div class="p-3 text-muted small">
  Save the record first to manage collaborators.
</div>
{% endif %}
{% endblock right_sidebar %}
```

- [ ] **Step 5: Run full test suite**

```bash
docker compose exec app python manage.py test pipes.configloader pipes.access --settings pipes.settings.local
```

Expected: all tests pass.

- [ ] **Step 6: Commit**

```bash
git add pipes/configloader/templates/ \
        pipes/configloader/views/ConfigRecordCreateView.py \
        pipes/configloader/views/ConfigRecordDeleteView.py \
        pipes/access/templates/access-user-search-results.html
git commit -m "feat(configloader): add Collaborators right-sidebar panel to config editor"
```

---

## Task 6: Wire up navigation and run full test suite

Add the "Groups" link to the workspace navigation and verify everything passes end-to-end.

**Files:**
- Modify: workspace left sidebar template (wherever the sidebar nav is defined)

- [ ] **Step 1: Find the workspace sidebar template**

```bash
find /path/to/pipes/pipes -name "workspace-left-sidebar.html"
```

Confirm its path — it is `{% include "workspace-left-sidebar.html" %}` in `config-record-create.html`.

- [ ] **Step 2: Add Access Groups link to workspace sidebar**

Open `pipes/workspace/templates/workspace-left-sidebar.html` (or wherever it lives). Add a link:

```html
<a href="{% url 'access_group_list' %}" class="nav-link {% if request.resolver_match.url_name == 'access_group_list' or 'access_group' in request.resolver_match.url_name %}active{% endif %}">
  <i class="fa-solid fa-users-gear me-2"></i>
  <span class="nav-label">My Groups</span>
</a>
```

Place it alongside the existing workspace nav items (Configs, Projects, etc.).

- [ ] **Step 3: Run full test suite**

```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local
```

Expected: all tests pass. Note any pre-existing failures and confirm only new tests are affected.

- [ ] **Step 4: Commit**

```bash
git add pipes/workspace/templates/workspace-left-sidebar.html
git commit -m "feat(workspace): add My Groups link to workspace sidebar"
```

---

## Self-Review

**Spec coverage check:**

| Spec requirement | Covered in task |
|---|---|
| Any authenticated user can create groups | Task 3 `AccessGroupCreateView` |
| Only group creator can manage group members | Task 3 `_get_group_or_403` guard |
| Delete group blocked when bindings exist | Task 3 `AccessGroupDeleteView` |
| User search endpoint | Task 2 `UserSearchView` |
| Collaborators panel in right sidebar | Task 5 |
| Viewer-only sees bindings list, no actions | Task 5 partial `{% if is_admin %}` |
| Admin can add group binding | Task 4 `ConfigRecordAccessGroupAddView` |
| Admin can revoke group binding | Task 4 `ConfigRecordAccessGroupRevokeView` |
| Admin can add user binding | Task 4 `ConfigRecordAccessUserAddView` |
| Admin can revoke user binding | Task 4 `ConfigRecordAccessUserRevokeView` |
| Creator binding is permanent | Task 4 `ConfigRecordAccessUserRevokeView` |
| Last-admin guard on revoke | Task 4 both revoke views via `_last_admin_check` |
| Duplicate binding returns inline error | Task 4 both add views |
| `LoginRequiredMixin` on create/delete views | Task 5 |
| Admin role check on delete | Task 5 `ConfigRecordDeleteView` |
| Group dropdown shows only user's own groups | Task 5 partial `user_groups` context |
| Role dropdown shows all 4 roles | Task 5 partial `roles` context |
| "Manage your groups" link in panel | Task 5 partial footer link |
| Groups link in workspace nav | Task 6 |
