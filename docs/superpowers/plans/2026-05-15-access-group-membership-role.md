# Access Group Membership Role Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the plain `AccessGroup.users` M2M with a `GroupMembership` through model that assigns each member a role, remove `role` from `GroupResourceBinding`, update role resolution, update all views and templates, and remove the direct-user collaborator UI.

**Architecture:** Add `GroupMembership(user, group, role)` as Django through model; data-migrate existing M2M rows to `GroupMembership` with Viewer role; update `get_user_role_on_object` to query via `GroupMembership`; update group detail views to create/delete `GroupMembership` rows and expose a role-update endpoint; update collaborator panel to remove role selector from group binding and remove direct-user add form entirely.

**Tech Stack:** Django 6, PostgreSQL, HTMX, Alpine.js, Bootstrap 5, Django TestCase

---

## File Map

| File | Change |
|------|--------|
| `pipes/access/models.py` | Add `GroupMembership`; update `AccessGroup.users`; remove `role` from `GroupResourceBinding` |
| `pipes/access/migrations/0002_group_membership.py` | New migration: create table, data-migrate, drop old M2M table, remove `GroupResourceBinding.role` |
| `pipes/access/utils.py` | Update `get_user_role_on_object` to query via `GroupMembership` |
| `pipes/access/views/AccessGroupDetailView.py` | Use `GroupMembership` queryset for members; add `role_id` to add/remove; add role update handler |
| `pipes/access/views/AccessGroupMemberRoleUpdateView.py` | New view: update `GroupMembership.role` |
| `pipes/access/views/__init__.py` | Export `AccessGroupMemberRoleUpdateView` |
| `pipes/access/urls.py` | Add role-update URL; add `_update_member_role` wrapper |
| `pipes/access/templates/access-group-members-partial.html` | Add Role column; inline role dropdown via HTMX |
| `pipes/access/templates/access-group-detail.html` | Add role selector to Add Member form |
| `pipes/configloader/views/ConfigRecordAccessGroupAddView.py` | Remove `role_id` from POST; remove `defaults={'role': role}` from `get_or_create` |
| `pipes/configloader/views/ConfigRecordAccessGroupRevokeView.py` | Update `_last_admin_check` to query via `GroupMembership` |
| `pipes/configloader/views/ConfigRecordAccessUserAddView.py` | Delete file |
| `pipes/configloader/views/ConfigRecordAccessUserRevokeView.py` | Delete file |
| `pipes/configloader/views/__init__.py` | Remove user add/revoke imports |
| `pipes/configloader/urls.py` | Remove user add/revoke URL patterns |
| `pipes/configloader/templates/partials/config-record-collaborators.html` | Remove role selector from add-group form; replace role badge with member count; remove entire "Add a User" section |
| `pipes/access/tests/test_models.py` | Rewrite to test `GroupMembership`; remove old M2M and `GroupResourceBinding.role` tests |
| `pipes/access/tests/test_utils.py` | Rewrite `get_user_role_on_object` tests to use `GroupMembership` |
| `pipes/access/tests/test_views.py` | Update add/remove member tests to pass `role_id`; add role-update test |
| `pipes/configloader/tests/test_config_record_access_views.py` | Remove user add/revoke tests; update group add/revoke tests (no role_id on add) |

---

### Task 1: Update models and write migration

**Files:**
- Modify: `pipes/access/models.py`
- Create: `pipes/access/migrations/0002_group_membership.py`

- [ ] **Step 1: Write failing model test**

```python
# pipes/access/tests/test_models.py  (replace entire file)
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.configloader.models import ConfigRecord


def make_user(username):
    return User.objects.create_user(username=username, password='pass', email=f'{username}@example.com')


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class GroupMembershipTest(TestCase):
    def setUp(self):
        self.viewer = make_role('Viewer', 1)
        self.editor = make_role('Editor', 3)
        self.group = AccessGroup.objects.create(name='Team A')
        self.user = make_user('alice')

    def test_add_member_with_role(self):
        GroupMembership.objects.create(user=self.user, group=self.group, role=self.viewer)
        self.assertIn(self.user, self.group.users.all())

    def test_membership_has_role(self):
        m = GroupMembership.objects.create(user=self.user, group=self.group, role=self.editor)
        self.assertEqual(m.role.name, 'Editor')

    def test_unique_together(self):
        GroupMembership.objects.create(user=self.user, group=self.group, role=self.viewer)
        from django.db import IntegrityError
        with self.assertRaises(IntegrityError):
            GroupMembership.objects.create(user=self.user, group=self.group, role=self.editor)

    def test_group_membership_is_through_model(self):
        self.assertEqual(AccessGroup.users.through, GroupMembership)


class GroupResourceBindingTest(TestCase):
    def setUp(self):
        self.viewer = make_role('Viewer', 1)
        self.group = AccessGroup.objects.create(name='Modellers')
        self.user = make_user('bob')
        GroupMembership.objects.create(user=self.user, group=self.group, role=self.viewer)
        self.record = ConfigRecord.objects.create(name='cfg', format='TOML', created_by=self.user)
        self.ct = ContentType.objects.get_for_model(ConfigRecord)

    def test_binding_has_no_role_field(self):
        binding = GroupResourceBinding.objects.create(
            group=self.group, content_type=self.ct, object_id=self.record.pk
        )
        self.assertFalse(hasattr(binding, 'role'))

    def test_unique_together(self):
        GroupResourceBinding.objects.create(
            group=self.group, content_type=self.ct, object_id=self.record.pk
        )
        from django.db import IntegrityError
        with self.assertRaises(IntegrityError):
            GroupResourceBinding.objects.create(
                group=self.group, content_type=self.ct, object_id=self.record.pk
            )


class UserResourceBindingTest(TestCase):
    def setUp(self):
        self.admin = make_role('Admin', 4)
        self.user = make_user('carol')
        self.record = ConfigRecord.objects.create(name='cfg2', format='TOML', created_by=self.user)
        self.ct = ContentType.objects.get_for_model(ConfigRecord)

    def test_creator_auto_binding_exists(self):
        self.assertTrue(
            UserResourceBinding.objects.filter(
                user=self.user, content_type=self.ct, object_id=self.record.pk, role__level=4
            ).exists()
        )
```

- [ ] **Step 2: Run test to verify it fails**

```bash
docker compose exec app python manage.py test pipes.access.tests.test_models --settings pipes.settings.local 2>&1 | tail -20
```

Expected: ImportError or AssertionError — `GroupMembership` does not exist yet.

- [ ] **Step 3: Update `pipes/access/models.py`**

```python
from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models


class AccessRole(models.Model):
    name = models.CharField(verbose_name='Role Name', max_length=30, unique=True)
    level = models.PositiveIntegerField(
        verbose_name='Level',
        help_text='Role level, higher means more privileges'
    )
    description = models.CharField(max_length=256, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Access Role'
        verbose_name_plural = 'Access Roles'
        db_table = 'pipes_access_roles'
        ordering = ['level']

    def __str__(self):
        return f"{self.name} (Level {self.level})"


class AccessGroup(models.Model):
    name = models.CharField(verbose_name='Group Name', max_length=256)
    description = models.CharField(max_length=256, null=True, blank=True)
    users = models.ManyToManyField(
        User,
        through='GroupMembership',
        related_name='access_groups',
        blank=True,
    )
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_access_groups',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Access Group'
        verbose_name_plural = 'Access Groups'
        db_table = 'pipes_access_groups'
        ordering = ['name']

    def __str__(self):
        return self.name


class GroupMembership(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='group_memberships')
    group = models.ForeignKey(AccessGroup, on_delete=models.CASCADE, related_name='memberships')
    role = models.ForeignKey(AccessRole, on_delete=models.CASCADE, related_name='group_memberships')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Group Membership'
        verbose_name_plural = 'Group Memberships'
        db_table = 'pipes_group_memberships'
        unique_together = ('user', 'group')

    def __str__(self):
        return f"{self.user.email} → {self.group.name} ({self.role.name})"


class GroupResourceBinding(models.Model):
    group = models.ForeignKey(AccessGroup, on_delete=models.CASCADE, related_name='resource_bindings')
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE, related_name='+')
    object_id = models.PositiveIntegerField()
    target = GenericForeignKey('content_type', 'object_id')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Group Resource Binding'
        verbose_name_plural = 'Group Resource Bindings'
        db_table = 'pipes_group_resource_bindings'
        unique_together = ('content_type', 'object_id', 'group')
        ordering = ['group__name']

    def __str__(self):
        return f"{self.group.name} → {self.content_type.model}:{self.object_id}"


class UserResourceBinding(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='resource_bindings')
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE, related_name='+')
    object_id = models.PositiveIntegerField()
    target = GenericForeignKey('content_type', 'object_id')
    role = models.ForeignKey(AccessRole, on_delete=models.CASCADE, related_name='user_bindings')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'User Resource Binding'
        verbose_name_plural = 'User Resource Bindings'
        db_table = 'pipes_user_resource_bindings'
        unique_together = ('user', 'content_type', 'object_id')
        ordering = ['user__username']

    def __str__(self):
        return f"{self.user.username} → {self.content_type.model}:{self.object_id} ({self.role.name})"
```

- [ ] **Step 4: Write the migration**

Create `pipes/access/migrations/0002_group_membership.py`:

```python
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('access', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # 1. Create GroupMembership table
        migrations.CreateModel(
            name='GroupMembership',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('group', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='memberships', to='access.accessgroup')),
                ('role', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='group_memberships', to='access.accessrole')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='group_memberships', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Group Membership',
                'verbose_name_plural': 'Group Memberships',
                'db_table': 'pipes_group_memberships',
                'unique_together': {('user', 'group')},
            },
        ),
        # 2. Data-migrate existing M2M rows → GroupMembership with Viewer role
        migrations.RunPython(
            _migrate_members_to_group_membership,
            reverse_code=migrations.RunPython.noop,
        ),
        # 3. Swap AccessGroup.users to use through=GroupMembership
        migrations.AlterField(
            model_name='accessgroup',
            name='users',
            field=models.ManyToManyField(
                blank=True,
                related_name='access_groups',
                through='access.GroupMembership',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        # 4. Drop the old auto-created M2M table
        migrations.RunSQL(
            'DROP TABLE IF EXISTS pipes_access_groups_users;',
            reverse_sql=migrations.RunSQL.noop,
        ),
        # 5. Remove role field from GroupResourceBinding
        migrations.RemoveField(
            model_name='groupresourcebinding',
            name='role',
        ),
    ]


def _migrate_members_to_group_membership(apps, schema_editor):
    AccessGroup = apps.get_model('access', 'AccessGroup')
    AccessRole = apps.get_model('access', 'AccessRole')
    GroupMembership = apps.get_model('access', 'GroupMembership')

    try:
        viewer_role = AccessRole.objects.get(name='Viewer')
    except AccessRole.DoesNotExist:
        # seedroles hasn't run — create a temporary Viewer role
        viewer_role = AccessRole.objects.create(name='Viewer', level=1)

    db_alias = schema_editor.connection.alias
    for group in AccessGroup.objects.using(db_alias).all():
        for user in group.users.using(db_alias).all():
            GroupMembership.objects.using(db_alias).get_or_create(
                user=user,
                group=group,
                defaults={'role': viewer_role},
            )
```

Note: the `_migrate_members_to_group_membership` function must be defined **before** `Migration` in the file — move it above the class.

- [ ] **Step 5: Verify migration file has the function before the class**

The final file structure must be:

```python
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def _migrate_members_to_group_membership(apps, schema_editor):
    ...  # as above


class Migration(migrations.Migration):
    ...  # as above
```

- [ ] **Step 6: Run migration**

```bash
docker compose exec app python manage.py migrate access --settings pipes.settings.local 2>&1 | tail -20
```

Expected: `Applying access.0002_group_membership... OK`

- [ ] **Step 7: Run tests**

```bash
docker compose exec app python manage.py test pipes.access.tests.test_models --settings pipes.settings.local 2>&1 | tail -20
```

Expected: all tests pass.

- [ ] **Step 8: Commit**

```bash
git add pipes/access/models.py pipes/access/migrations/0002_group_membership.py pipes/access/tests/test_models.py
git commit -m "feat(access): add GroupMembership through model; remove role from GroupResourceBinding"
```

---

### Task 2: Update role resolution utility

**Files:**
- Modify: `pipes/access/utils.py`
- Modify: `pipes/access/tests/test_utils.py`

- [ ] **Step 1: Write failing utils tests**

```python
# pipes/access/tests/test_utils.py  (replace entire file)
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import get_user_role_on_object, user_has_role_on_object
from pipes.configloader.models import ConfigRecord


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class GetUserRoleTest(TestCase):

    def setUp(self):
        self.viewer = make_role('Viewer', 1)
        self.editor = make_role('Editor', 3)
        self.admin = make_role('Admin', 4)
        self.user = User.objects.create_user(username='u', password='pass')
        self.other = User.objects.create_user(username='o', password='pass')
        # post_save signal auto-creates Admin URB for created_by
        self.record = ConfigRecord.objects.create(name='cfg', format='TOML', created_by=self.user)
        self.ct = ContentType.objects.get_for_model(ConfigRecord)

    def test_returns_none_for_unbound_user(self):
        self.assertIsNone(get_user_role_on_object(self.other, self.record))

    def test_returns_creator_direct_binding_role(self):
        result = get_user_role_on_object(self.user, self.record)
        self.assertEqual(result.level, 4)

    def test_group_membership_role_used_when_group_bound(self):
        group = AccessGroup.objects.create(name='grp')
        GroupMembership.objects.create(user=self.other, group=group, role=self.editor)
        GroupResourceBinding.objects.create(
            group=group, content_type=self.ct, object_id=self.record.pk
        )
        result = get_user_role_on_object(self.other, self.record)
        self.assertEqual(result.name, 'Editor')

    def test_highest_role_wins_across_direct_and_group(self):
        # Downgrade direct binding to Viewer
        UserResourceBinding.objects.filter(
            user=self.user, content_type=self.ct, object_id=self.record.pk
        ).update(role=self.viewer)
        # Add group membership as Editor, bind group to record
        group = AccessGroup.objects.create(name='grp2')
        GroupMembership.objects.create(user=self.user, group=group, role=self.editor)
        GroupResourceBinding.objects.create(
            group=group, content_type=self.ct, object_id=self.record.pk
        )
        result = get_user_role_on_object(self.user, self.record)
        self.assertEqual(result.name, 'Editor')

    def test_highest_role_wins_across_multiple_groups(self):
        g1 = AccessGroup.objects.create(name='g1')
        GroupMembership.objects.create(user=self.other, group=g1, role=self.viewer)
        GroupResourceBinding.objects.create(group=g1, content_type=self.ct, object_id=self.record.pk)
        g2 = AccessGroup.objects.create(name='g2')
        GroupMembership.objects.create(user=self.other, group=g2, role=self.admin)
        GroupResourceBinding.objects.create(group=g2, content_type=self.ct, object_id=self.record.pk)
        result = get_user_role_on_object(self.other, self.record)
        self.assertEqual(result.level, 4)

    def test_group_membership_without_binding_gives_no_access(self):
        group = AccessGroup.objects.create(name='unbound')
        GroupMembership.objects.create(user=self.other, group=group, role=self.admin)
        # group not bound to record
        self.assertIsNone(get_user_role_on_object(self.other, self.record))

    def test_user_has_role_on_object_true_when_meets_min(self):
        self.assertTrue(user_has_role_on_object(self.user, self.record, min_level=4))

    def test_user_has_role_on_object_false_when_below_min(self):
        UserResourceBinding.objects.filter(
            user=self.user, content_type=self.ct, object_id=self.record.pk
        ).update(role=self.viewer)
        self.assertFalse(user_has_role_on_object(self.user, self.record, min_level=3))
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.access.tests.test_utils --settings pipes.settings.local 2>&1 | tail -20
```

Expected: `test_group_membership_role_used_when_group_bound` fails — old query uses `GroupResourceBinding.role`.

- [ ] **Step 3: Update `pipes/access/utils.py`**

```python
from django.contrib.contenttypes.models import ContentType

from pipes.access.models import AccessRole, GroupMembership, UserResourceBinding


def get_user_role_on_object(user, obj):
    if not getattr(user, 'pk', None):
        return None
    ct = ContentType.objects.get_for_model(obj)

    direct = UserResourceBinding.objects.filter(
        user=user, content_type=ct, object_id=obj.pk
    ).select_related('role').first()

    group_roles = GroupMembership.objects.filter(
        user=user,
        group__resource_bindings__content_type=ct,
        group__resource_bindings__object_id=obj.pk,
    ).select_related('role').values_list('role__level', 'role__name', 'role__pk')

    candidates = []
    if direct:
        candidates.append(direct.role)
    for level, name, pk in group_roles:
        candidates.append(AccessRole(pk=pk, name=name, level=level))

    if not candidates:
        return None
    return max(candidates, key=lambda r: r.level)


def user_has_role_on_object(user, obj, min_level):
    role = get_user_role_on_object(user, obj)
    return role is not None and role.level >= min_level
```

- [ ] **Step 4: Run tests**

```bash
docker compose exec app python manage.py test pipes.access.tests.test_utils --settings pipes.settings.local 2>&1 | tail -20
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add pipes/access/utils.py pipes/access/tests/test_utils.py
git commit -m "feat(access): update get_user_role_on_object to use GroupMembership"
```

---

### Task 3: Update group detail view and add role-update view

**Files:**
- Modify: `pipes/access/views/AccessGroupDetailView.py`
- Create: `pipes/access/views/AccessGroupMemberRoleUpdateView.py`
- Modify: `pipes/access/views/__init__.py`
- Modify: `pipes/access/urls.py`

- [ ] **Step 1: Write failing view tests**

```python
# pipes/access/tests/test_views.py  (replace entire file)
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
from pipes.configloader.models import ConfigRecord


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class AccessGroupListViewTest(TestCase):
    def setUp(self):
        make_role('Admin', 4)
        self.user = User.objects.create_user(username='owner', password='pass')
        self.other = User.objects.create_user(username='other', password='pass')

    def test_unauthenticated_redirects(self):
        self.assertEqual(self.client.get(reverse('access_group_list')).status_code, 302)

    def test_only_shows_groups_created_by_user(self):
        my_group = AccessGroup.objects.create(name='Mine', created_by=self.user)
        AccessGroup.objects.create(name='Theirs', created_by=self.other)
        self.client.force_login(self.user)
        groups = list(self.client.get(reverse('access_group_list')).context['access_groups'])
        self.assertIn(my_group, groups)
        self.assertNotIn(AccessGroup.objects.get(name='Theirs'), groups)


class AccessGroupCreateViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='owner', password='pass')

    def test_get_renders_form(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('access_group_create')).status_code, 200)

    def test_post_creates_group_and_redirects(self):
        self.client.force_login(self.user)
        resp = self.client.post(reverse('access_group_create'), {'name': 'New Group', 'description': 'Desc'})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(AccessGroup.objects.get(name='New Group').created_by, self.user)

    def test_post_missing_name_rerenders_form(self):
        self.client.force_login(self.user)
        resp = self.client.post(reverse('access_group_create'), {'name': ''})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'required')


class AccessGroupDetailViewTest(TestCase):
    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.editor_role = make_role('Editor', 3)
        make_role('Admin', 4)
        self.owner = User.objects.create_user(username='owner', password='pass')
        self.member = User.objects.create_user(username='member', password='pass')
        self.outsider = User.objects.create_user(username='outsider', password='pass')
        self.group = AccessGroup.objects.create(name='GRP', created_by=self.owner)

    def test_owner_can_view(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse('access_group_detail', args=[self.group.pk])).status_code, 200)

    def test_outsider_gets_403(self):
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('access_group_detail', args=[self.group.pk])).status_code, 403)

    def test_add_member_creates_group_membership_with_role(self):
        self.client.force_login(self.owner)
        resp = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'user_id': self.member.pk, 'role_id': self.viewer_role.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(GroupMembership.objects.filter(
            user=self.member, group=self.group, role=self.viewer_role
        ).exists())

    def test_add_member_without_role_id_returns_error(self):
        self.client.force_login(self.owner)
        resp = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'user_id': self.member.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(GroupMembership.objects.filter(user=self.member, group=self.group).exists())

    def test_remove_member_deletes_group_membership(self):
        GroupMembership.objects.create(user=self.member, group=self.group, role=self.viewer_role)
        self.client.force_login(self.owner)
        resp = self.client.post(
            reverse('access_group_member_remove', args=[self.group.pk, self.member.pk]),
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(GroupMembership.objects.filter(user=self.member, group=self.group).exists())

    def test_update_member_role(self):
        GroupMembership.objects.create(user=self.member, group=self.group, role=self.viewer_role)
        self.client.force_login(self.owner)
        resp = self.client.post(
            reverse('access_group_member_role_update', args=[self.group.pk, self.member.pk]),
            {'role_id': self.editor_role.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            GroupMembership.objects.get(user=self.member, group=self.group).role,
            self.editor_role,
        )

    def test_non_owner_cannot_add_member(self):
        self.client.force_login(self.outsider)
        resp = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'user_id': self.member.pk, 'role_id': self.viewer_role.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 403)

    def test_unauthenticated_cannot_add_member(self):
        resp = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'user_id': self.member.pk, 'role_id': self.viewer_role.pk},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/account/login/', resp['Location'])


class AccessGroupDeleteViewTest(TestCase):
    def setUp(self):
        make_role('Admin', 4)
        self.owner = User.objects.create_user(username='owner2', password='pass')
        self.other = User.objects.create_user(username='other2', password='pass')
        self.group = AccessGroup.objects.create(name='GRP2', created_by=self.owner)

    def test_owner_can_delete_unbound_group(self):
        self.client.force_login(self.owner)
        resp = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(AccessGroup.objects.filter(pk=self.group.pk).exists())

    def test_delete_blocked_when_group_has_bindings(self):
        record = ConfigRecord.objects.create(name='cfg', format='TOML', created_by=self.owner)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        GroupResourceBinding.objects.create(group=self.group, content_type=ct, object_id=record.pk)
        self.client.force_login(self.owner)
        resp = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'bound to')
        self.assertTrue(AccessGroup.objects.filter(pk=self.group.pk).exists())

    def test_non_owner_gets_403(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(reverse('access_group_delete', args=[self.group.pk])).status_code, 403)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.access.tests.test_views --settings pipes.settings.local 2>&1 | tail -30
```

Expected: multiple failures — `access_group_member_role_update` URL not found, add member doesn't use `role_id`.

- [ ] **Step 3: Update `pipes/access/views/AccessGroupDetailView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, AccessRole, GroupMembership


class AccessGroupDetailView(LoginRequiredMixin, View):

    def _get_group_or_403(self, request, pk):
        group = get_object_or_404(AccessGroup, pk=pk)
        if group.created_by != request.user:
            return None, HttpResponseForbidden('You do not have permission to manage this group.')
        return group, None

    def _base_ctx(self, group):
        members = group.memberships.select_related('user', 'role').order_by('user__email')
        roles = AccessRole.objects.all().order_by('level')
        return {
            'right_sidebar_expanded': True,
            'group': group,
            'members': members,
            'roles': roles,
        }

    def get(self, request, pk, *args, **kwargs):
        group, error = self._get_group_or_403(request, pk)
        if error:
            return error
        return render(request, 'access-group-detail.html', self._base_ctx(group))

    def post_add_member(self, request, pk):
        group, error = self._get_group_or_403(request, pk)
        if error:
            return error
        user_id = request.POST.get('user_id')
        role_id = request.POST.get('role_id')
        add_error = None
        if user_id and role_id:
            try:
                user = User.objects.get(pk=user_id)
                role = AccessRole.objects.get(pk=role_id)
                _, created = GroupMembership.objects.get_or_create(
                    user=user, group=group, defaults={'role': role}
                )
                if not created:
                    add_error = f'{user.email} is already a member of this group.'
            except (User.DoesNotExist, AccessRole.DoesNotExist):
                add_error = 'Invalid user or role.'
        else:
            add_error = 'A role must be selected.'
        ctx = self._base_ctx(group)
        if add_error:
            ctx['error'] = add_error
        if request.headers.get('HX-Request'):
            return render(request, 'access-group-members-partial.html', ctx)
        return render(request, 'access-group-detail.html', ctx)

    def post_remove_member(self, request, pk, uid):
        group, error = self._get_group_or_403(request, pk)
        if error:
            return error
        GroupMembership.objects.filter(user_id=uid, group=group).delete()
        ctx = self._base_ctx(group)
        if request.headers.get('HX-Request'):
            return render(request, 'access-group-members-partial.html', ctx)
        return render(request, 'access-group-detail.html', ctx)
```

- [ ] **Step 4: Create `pipes/access/views/AccessGroupMemberRoleUpdateView.py`**

```python
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View
from django.contrib.auth.mixins import LoginRequiredMixin

from pipes.access.models import AccessGroup, AccessRole, GroupMembership


class AccessGroupMemberRoleUpdateView(LoginRequiredMixin, View):

    def post(self, request, pk, uid):
        group = get_object_or_404(AccessGroup, pk=pk)
        if group.created_by != request.user:
            return HttpResponseForbidden()
        role_id = request.POST.get('role_id')
        role = get_object_or_404(AccessRole, pk=role_id)
        GroupMembership.objects.filter(user_id=uid, group=group).update(role=role)
        members = group.memberships.select_related('user', 'role').order_by('user__email')
        roles = AccessRole.objects.all().order_by('level')
        ctx = {'group': group, 'members': members, 'roles': roles}
        if request.headers.get('HX-Request'):
            return render(request, 'access-group-members-partial.html', ctx)
        return render(request, 'access-group-detail.html', {**ctx, 'right_sidebar_expanded': True})
```

- [ ] **Step 5: Update `pipes/access/views/__init__.py`**

```python
from .AccessGroupCreateView import AccessGroupCreateView
from .AccessGroupDeleteView import AccessGroupDeleteView
from .AccessGroupDetailView import AccessGroupDetailView
from .AccessGroupListView import AccessGroupListView
from .AccessGroupMemberRoleUpdateView import AccessGroupMemberRoleUpdateView
from .AccessRoleListView import AccessRoleListView
from .UserSearchView import UserSearchView

__all__ = [
    'AccessRoleListView',
    'AccessGroupListView',
    'AccessGroupCreateView',
    'AccessGroupDetailView',
    'AccessGroupDeleteView',
    'AccessGroupMemberRoleUpdateView',
    'UserSearchView',
]
```

- [ ] **Step 6: Update `pipes/access/urls.py`**

```python
from django.contrib.auth.decorators import login_required
from django.urls import path

from .views import (
    AccessRoleListView,
    AccessGroupListView,
    AccessGroupCreateView,
    AccessGroupDetailView,
    AccessGroupDeleteView,
    AccessGroupMemberRoleUpdateView,
    UserSearchView,
)
from .views.AccessGroupDetailView import AccessGroupDetailView as _AGDetail


@login_required
def _add_member(request, pk):
    return _AGDetail().post_add_member(request, pk)


@login_required
def _remove_member(request, pk, uid):
    return _AGDetail().post_remove_member(request, pk, uid)


urlpatterns = [
    path('access/roles/', AccessRoleListView.as_view(), name='access_role_list'),
    path('access/groups/', AccessGroupListView.as_view(), name='access_group_list'),
    path('access/groups/create/', AccessGroupCreateView.as_view(), name='access_group_create'),
    path('access/groups/<int:pk>/', AccessGroupDetailView.as_view(), name='access_group_detail'),
    path('access/groups/<int:pk>/members/add/', _add_member, name='access_group_member_add'),
    path('access/groups/<int:pk>/members/<int:uid>/remove/', _remove_member, name='access_group_member_remove'),
    path('access/groups/<int:pk>/members/<int:uid>/role/', AccessGroupMemberRoleUpdateView.as_view(), name='access_group_member_role_update'),
    path('access/groups/<int:pk>/delete/', AccessGroupDeleteView.as_view(), name='access_group_delete'),
    path('access/users/search/', UserSearchView.as_view(), name='access_user_search'),
]
```

- [ ] **Step 7: Run tests**

```bash
docker compose exec app python manage.py test pipes.access.tests.test_views --settings pipes.settings.local 2>&1 | tail -30
```

Expected: all pass.

- [ ] **Step 8: Commit**

```bash
git add pipes/access/views/AccessGroupDetailView.py pipes/access/views/AccessGroupMemberRoleUpdateView.py pipes/access/views/__init__.py pipes/access/urls.py pipes/access/tests/test_views.py
git commit -m "feat(access): update group detail view to use GroupMembership; add role-update endpoint"
```

---

### Task 4: Update group detail templates

**Files:**
- Modify: `pipes/access/templates/access-group-members-partial.html`
- Modify: `pipes/access/templates/access-group-detail.html`

- [ ] **Step 1: Update `pipes/access/templates/access-group-members-partial.html`**

The `members` context variable is now a `GroupMembership` queryset, not a `User` queryset. Each item has `.user` and `.role`.

```html
{% if error %}
<div class="alert alert-danger py-1 px-2 small mb-2">{{ error }}</div>
{% endif %}
{% if members %}
<table class="table table-striped k-table">
  <thead>
    <tr>
      <th scope="col">Email</th>
      <th scope="col">Full Name</th>
      <th scope="col">Role</th>
      <th scope="col"></th>
    </tr>
  </thead>
  <tbody>
    {% for membership in members %}
    <tr>
      <td>{{ membership.user.email|default:"—" }}</td>
      <td>{{ membership.user.get_full_name|default:"—" }}</td>
      <td>
        <form hx-post="{% url 'access_group_member_role_update' group.pk membership.user.pk %}"
              hx-target="#members-list"
              hx-swap="innerHTML"
              hx-trigger="change">
          {% csrf_token %}
          <select name="role_id" class="form-select form-select-sm" style="width:auto;">
            {% for role in roles %}
            <option value="{{ role.pk }}" {% if role.pk == membership.role.pk %}selected{% endif %}>
              {{ role.name }}
            </option>
            {% endfor %}
          </select>
        </form>
      </td>
      <td class="text-end">
        <form hx-post="{% url 'access_group_member_remove' group.pk membership.user.pk %}"
              hx-target="#members-list"
              hx-swap="innerHTML">
          {% csrf_token %}
          <button type="submit" class="btn btn-link text-danger p-0">
            <i class="fa-solid fa-xmark fa-sm"></i>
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

- [ ] **Step 2: Update Add Member section in `pipes/access/templates/access-group-detail.html`**

Add a role selector to the Add Member form. Replace the current `x-data` section:

```html
  <div class="mt-5" x-data="{ userId: '', selectedName: '' }" @user-selected.window="userId = $event.detail.id; selectedName = $event.detail.name">
    <h6 class="fw-semibold mb-3"><i class="fa-solid fa-user-plus me-2 text-secondary"></i>Add Member</h6>
    <div class="d-flex gap-2 align-items-start flex-wrap">
      <div class="position-relative" style="width:360px;">
        <input type="text" class="form-control"
               placeholder="Search by email…"
               name="q"
               hx-get="{% url 'access_user_search' %}"
               hx-trigger="input changed delay:300ms"
               hx-target="#user-search-results"
               hx-include="[name='q']">
        <div id="user-search-results" class="position-absolute w-100" style="z-index:100;top:100%;"></div>
      </div>
      <form hx-post="{% url 'access_group_member_add' group.pk %}"
            hx-target="#members-list"
            hx-swap="innerHTML"
            class="d-flex gap-2 align-items-start">
        {% csrf_token %}
        <input type="hidden" name="user_id" id="selected-user-id" x-bind:value="userId">
        <select name="role_id" class="form-select" style="width:auto;">
          {% for role in roles %}
          <option value="{{ role.pk }}">{{ role.name }}</option>
          {% endfor %}
        </select>
        <button type="submit" class="btn btn-sm"
                style="background-color:#0079C2;color:#fff;"
                x-bind:disabled="!userId">
          <i class="fa-solid fa-plus me-1"></i>Add
        </button>
      </form>
    </div>
    <div class="mt-1">
      <small class="text-muted" x-show="!selectedName">Type an email, then click a result to select and add.</small>
      <small class="text-success" x-show="selectedName">
        <i class="fa-solid fa-check me-1"></i>Selected: <span x-text="selectedName"></span>
      </small>
    </div>
  </div>
```

- [ ] **Step 3: Verify the page renders without errors**

```bash
docker compose exec app python manage.py test pipes.access --settings pipes.settings.local 2>&1 | tail -20
```

Expected: all pass.

- [ ] **Step 4: Commit**

```bash
git add pipes/access/templates/access-group-members-partial.html pipes/access/templates/access-group-detail.html
git commit -m "feat(access): update member table with Role column and role selector in Add Member form"
```

---

### Task 5: Update collaborator panel — remove role from group binding, remove direct-user UI

**Files:**
- Modify: `pipes/configloader/views/ConfigRecordAccessGroupAddView.py`
- Modify: `pipes/configloader/views/ConfigRecordAccessGroupRevokeView.py`
- Delete: `pipes/configloader/views/ConfigRecordAccessUserAddView.py`
- Delete: `pipes/configloader/views/ConfigRecordAccessUserRevokeView.py`
- Modify: `pipes/configloader/views/__init__.py`
- Modify: `pipes/configloader/urls.py`
- Modify: `pipes/configloader/templates/partials/config-record-collaborators.html`

- [ ] **Step 1: Write failing tests**

```python
# pipes/configloader/tests/test_config_record_access_views.py  (replace entire file)
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.configloader.models import ConfigRecord


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ConfigRecordAccessGroupAddViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        make_role('Viewer', 1)
        make_role('Editor', 3)
        self.admin_user = User.objects.create_user(username='admin_user', password='pass')
        self.viewer_user = User.objects.create_user(username='viewer_user', password='pass')
        # post_save signal auto-creates Admin URB for admin_user
        self.record = ConfigRecord.objects.create(name='cfg-group-add', format='TOML', created_by=self.admin_user)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.get_or_create(
            user=self.viewer_user, content_type=ct, object_id=self.record.pk,
            defaults={'role': AccessRole.objects.get(name='Viewer')}
        )
        self.group = AccessGroup.objects.create(name='Test Group', created_by=self.admin_user)
        self.url = reverse('config_record_access_group_add', kwargs={'pk': self.record.pk})

    def test_non_admin_gets_403(self):
        self.client.login(username='viewer_user', password='pass')
        resp = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(resp.status_code, 403)

    def test_admin_can_add_group_binding_without_role(self):
        self.client.login(username='admin_user', password='pass')
        resp = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(resp.status_code, 200)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        self.assertTrue(GroupResourceBinding.objects.filter(
            group=self.group, content_type=ct, object_id=self.record.pk
        ).exists())

    def test_duplicate_group_binding_returns_error(self):
        self.client.login(username='admin_user', password='pass')
        self.client.post(self.url, {'group_id': self.group.pk})
        resp = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'already has access')


class ConfigRecordAccessGroupRevokeViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        make_role('Editor', 3)
        self.admin_user = User.objects.create_user(username='admin_user2', password='pass')
        self.record = ConfigRecord.objects.create(name='cfg-group-revoke', format='TOML', created_by=self.admin_user)
        self.group = AccessGroup.objects.create(name='Test Group 2', created_by=self.admin_user)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        self.grb = GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.record.pk
        )
        self.url = reverse('config_record_access_group_revoke', kwargs={'pk': self.record.pk, 'gid': self.group.pk})

    def test_admin_can_revoke_group_binding(self):
        self.client.login(username='admin_user2', password='pass')
        resp = self.client.post(self.url)
        self.assertEqual(resp.status_code, 200)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        self.assertFalse(GroupResourceBinding.objects.filter(
            group=self.group, content_type=ct, object_id=self.record.pk
        ).exists())

    def test_cannot_revoke_last_admin_via_group(self):
        # Remove admin_user's direct URB; give them Admin access only via group membership
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.filter(user=self.admin_user, content_type=ct, object_id=self.record.pk).delete()
        GroupMembership.objects.create(user=self.admin_user, group=self.group, role=self.admin_role)
        self.client.login(username='admin_user2', password='pass')
        resp = self.client.post(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'at least one Admin')
        self.assertTrue(GroupResourceBinding.objects.filter(pk=self.grb.pk).exists())


class UserCollaboratorURLsRemovedTest(TestCase):
    def test_config_record_access_user_add_url_does_not_exist(self):
        from django.urls import NoReverseMatch
        with self.assertRaises(NoReverseMatch):
            reverse('config_record_access_user_add', kwargs={'pk': 1})

    def test_config_record_access_user_revoke_url_does_not_exist(self):
        from django.urls import NoReverseMatch
        with self.assertRaises(NoReverseMatch):
            reverse('config_record_access_user_revoke', kwargs={'pk': 1, 'uid': 1})
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
docker compose exec app python manage.py test pipes.configloader.tests.test_config_record_access_views --settings pipes.settings.local 2>&1 | tail -30
```

Expected: failures — `test_admin_can_add_group_binding_without_role` fails (view still expects `role_id`); URL removal tests fail.

- [ ] **Step 3: Update `pipes/configloader/views/ConfigRecordAccessGroupAddView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, AccessRole, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.configloader.models import ConfigRecord


def _render_collaborators_partial(request, record, error=None):
    ct = ContentType.objects.get_for_model(ConfigRecord)
    group_bindings = GroupResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk
    ).select_related('group').annotate_member_count()
    user_bindings = UserResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk
    ).select_related('user', 'role')
    user_groups = AccessGroup.objects.filter(created_by=request.user)
    is_admin = user_has_role_on_object(request.user, record, min_level=4)
    return render(request, 'partials/config-record-collaborators.html', {
        'record': record,
        'group_bindings': group_bindings,
        'user_bindings': user_bindings,
        'user_groups': user_groups,
        'is_admin': is_admin,
        'creator': record.created_by,
        'error': error,
    })


class ConfigRecordAccessGroupAddView(LoginRequiredMixin, View):

    def post(self, request, pk):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not user_has_role_on_object(request.user, record, min_level=4):
            return HttpResponseForbidden()

        group_id = request.POST.get('group_id')
        group = get_object_or_404(AccessGroup, pk=group_id, created_by=request.user)

        ct = ContentType.objects.get_for_model(ConfigRecord)
        _, created = GroupResourceBinding.objects.get_or_create(
            group=group,
            content_type=ct,
            object_id=record.pk,
        )
        if not created:
            error = f'"{group.name}" already has access to this record.'
            return _render_collaborators_partial(request, record, error=error)

        return _render_collaborators_partial(request, record)
```

Note: `annotate_member_count()` does not exist yet — replace it with a simpler approach: just use `select_related('group')` and count members in the template via `binding.group.memberships.count`. Update the call:

```python
    group_bindings = GroupResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk
    ).select_related('group')
```

- [ ] **Step 4: Update `pipes/configloader/views/ConfigRecordAccessGroupRevokeView.py`**

```python
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.configloader.models import ConfigRecord
from pipes.configloader.views.ConfigRecordAccessGroupAddView import _render_collaborators_partial


def _last_admin_check(record, exclude_grb_pk=None):
    """Return True if at least one Admin binding (level >= 4) would remain after exclusion."""
    ct = ContentType.objects.get_for_model(ConfigRecord)

    # Direct Admin bindings (creator auto-binding)
    if UserResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk, role__level__gte=4
    ).exists():
        return True

    # Admin via group membership on any bound group (excluding the one being revoked)
    grb_qs = GroupResourceBinding.objects.filter(content_type=ct, object_id=record.pk)
    if exclude_grb_pk:
        grb_qs = grb_qs.exclude(pk=exclude_grb_pk)

    return GroupMembership.objects.filter(
        role__level__gte=4,
        group__resource_bindings__in=grb_qs,
    ).exists()


class ConfigRecordAccessGroupRevokeView(LoginRequiredMixin, View):

    def post(self, request, pk, gid):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not user_has_role_on_object(request.user, record, min_level=4):
            return HttpResponseForbidden()

        ct = ContentType.objects.get_for_model(ConfigRecord)
        binding = GroupResourceBinding.objects.filter(
            group_id=gid, content_type=ct, object_id=record.pk
        ).first()

        if binding is None:
            return _render_collaborators_partial(request, record)

        if not _last_admin_check(record, exclude_grb_pk=binding.pk):
            error = 'Cannot revoke: at least one Admin must remain on this record.'
            return _render_collaborators_partial(request, record, error=error)

        binding.delete()
        return _render_collaborators_partial(request, record)
```

- [ ] **Step 5: Delete the direct-user views**

```bash
rm pipes/configloader/views/ConfigRecordAccessUserAddView.py
rm pipes/configloader/views/ConfigRecordAccessUserRevokeView.py
```

- [ ] **Step 6: Update `pipes/configloader/views/__init__.py`**

```python
from .ConfigRecordAccessGroupAddView import ConfigRecordAccessGroupAddView
from .ConfigRecordAccessGroupRevokeView import ConfigRecordAccessGroupRevokeView
from .ConfigRecordCreateView import ConfigRecordCreateView
from .ConfigRecordDeleteView import ConfigRecordDeleteView
from .ConfigRecordListView import ConfigRecordListView
```

- [ ] **Step 7: Update `pipes/configloader/urls.py`**

```python
from django.urls import path

from .apis import ConfigSubmitAPI, ConfigValidateAPI
from .views import (
    ConfigRecordAccessGroupAddView,
    ConfigRecordAccessGroupRevokeView,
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
] + apipatterns
```

- [ ] **Step 8: Run tests**

```bash
docker compose exec app python manage.py test pipes.configloader.tests.test_config_record_access_views --settings pipes.settings.local 2>&1 | tail -30
```

Expected: all pass.

- [ ] **Step 9: Run full test suite to catch any regressions**

```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local 2>&1 | tail -40
```

Expected: all pass.

- [ ] **Step 10: Commit**

```bash
git add pipes/configloader/views/ConfigRecordAccessGroupAddView.py pipes/configloader/views/ConfigRecordAccessGroupRevokeView.py pipes/configloader/views/__init__.py pipes/configloader/urls.py pipes/configloader/tests/test_config_record_access_views.py
git commit -m "feat(configloader): remove role from group binding; remove direct-user collaborator views"
```

---

### Task 6: Update collaborator panel template

**Files:**
- Modify: `pipes/configloader/templates/partials/config-record-collaborators.html`

- [ ] **Step 1: Replace `pipes/configloader/templates/partials/config-record-collaborators.html`**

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
        <span class="badge rounded-pill text-bg-secondary" style="font-size:0.65rem;">
          {{ binding.group.memberships.count }} member{{ binding.group.memberships.count|pluralize }}
        </span>
        {% if is_admin %}
        <form hx-post="{% url 'config_record_access_group_revoke' record.pk binding.group.pk %}"
              hx-target="#collaborators-panel-body"
              hx-swap="outerHTML">
          {% csrf_token %}
          <button type="submit" class="btn btn-link btn-sm text-danger p-0" title="Revoke access">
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

  <h6 class="small fw-semibold text-uppercase text-muted mb-2">Creator</h6>
  <ul class="list-unstyled mb-3">
    {% for binding in user_bindings %}
    {% if binding.user == creator %}
    <li class="small text-muted">
      {{ binding.user.email }}
      <span class="badge ms-1" style="background-color:#626D72;font-size:0.65rem;">{{ binding.role.name }}</span>
    </li>
    {% endif %}
    {% endfor %}
  </ul>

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
    <button type="submit" class="btn btn-sm w-100" style="background-color:#0079C2;color:#fff;">
      Grant Group Access
    </button>
  </form>
  {% endif %}

  <hr class="my-2">
  <a href="{% url 'access_group_list' %}" class="small text-muted">
    <i class="fa-solid fa-arrow-right me-1"></i>Manage your groups
  </a>

</div>
```

- [ ] **Step 2: Run full test suite**

```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local 2>&1 | tail -40
```

Expected: all pass.

- [ ] **Step 3: Commit**

```bash
git add pipes/configloader/templates/partials/config-record-collaborators.html
git commit -m "feat(configloader): update collaborator panel — member count badge, remove direct-user add form"
```

---

### Task 7: Final verification

- [ ] **Step 1: Run full test suite one final time**

```bash
docker compose exec app python manage.py test pipes --settings pipes.settings.local 2>&1 | tail -40
```

Expected: all pass, 0 failures, 0 errors.

- [ ] **Step 2: Verify migration applies cleanly on a fresh DB**

```bash
docker compose exec app python manage.py migrate --settings pipes.settings.local 2>&1 | tail -20
```

Expected: all migrations applied, no errors.

- [ ] **Step 3: Seed roles**

```bash
docker compose exec app python manage.py seedroles --settings pipes.settings.local
```

Expected: `Roles seeding done.`
