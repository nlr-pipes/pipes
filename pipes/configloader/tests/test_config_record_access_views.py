from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupResourceBinding, UserResourceBinding
from pipes.configloader.models import ConfigRecord


class ConfigRecordAccessGroupAddViewTest(TestCase):

    def setUp(self):
        # Ensure roles exist (signal may already create Admin)
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4, 'description': 'Admin role'})
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1, 'description': 'Viewer role'})
        AccessRole.objects.get_or_create(name='Contributor', defaults={'level': 2, 'description': 'Contributor role'})
        AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3, 'description': 'Editor role'})

        self.admin_user = User.objects.create_user(username='admin_user', password='pass')
        self.viewer_user = User.objects.create_user(username='viewer_user', password='pass')

        # Creating the record auto-creates Admin binding for admin_user via post_save signal
        self.record = ConfigRecord.objects.create(
            name='cfg-group-add', format='TOML', created_by=self.admin_user
        )

        # Give viewer_user a Viewer binding
        viewer_role = AccessRole.objects.get(name='Viewer')
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.create(
            user=self.viewer_user,
            content_type=ct,
            object_id=self.record.pk,
            role=viewer_role,
        )

        self.group = AccessGroup.objects.create(name='Test Group', created_by=self.admin_user)
        self.admin_role = AccessRole.objects.get(name='Admin')
        self.url = reverse('config_record_access_group_add', kwargs={'pk': self.record.pk})

    def test_non_admin_gets_403(self):
        self.client.login(username='viewer_user', password='pass')
        editor_role = AccessRole.objects.get(name='Editor')
        resp = self.client.post(self.url, {'group_id': self.group.pk, 'role_id': editor_role.pk})
        self.assertEqual(resp.status_code, 403)

    def test_admin_can_add_group_binding(self):
        self.client.login(username='admin_user', password='pass')
        editor_role = AccessRole.objects.get(name='Editor')
        resp = self.client.post(self.url, {'group_id': self.group.pk, 'role_id': editor_role.pk})
        self.assertEqual(resp.status_code, 200)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        self.assertTrue(
            GroupResourceBinding.objects.filter(
                group=self.group, content_type=ct, object_id=self.record.pk
            ).exists()
        )

    def test_duplicate_group_binding_returns_200_with_error(self):
        self.client.login(username='admin_user', password='pass')
        editor_role = AccessRole.objects.get(name='Editor')
        # First add
        self.client.post(self.url, {'group_id': self.group.pk, 'role_id': editor_role.pk})
        # Second add (duplicate)
        resp = self.client.post(self.url, {'group_id': self.group.pk, 'role_id': editor_role.pk})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'already has access')


class ConfigRecordAccessGroupRevokeViewTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4, 'description': 'Admin role'})
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1, 'description': 'Viewer role'})
        AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3, 'description': 'Editor role'})

        self.admin_user = User.objects.create_user(username='admin_user2', password='pass')
        # Creating the record auto-creates Admin binding for admin_user via post_save signal
        self.record = ConfigRecord.objects.create(
            name='cfg-group-revoke', format='TOML', created_by=self.admin_user
        )

        self.group = AccessGroup.objects.create(name='Test Group 2', created_by=self.admin_user)
        editor_role = AccessRole.objects.get(name='Editor')
        ct = ContentType.objects.get_for_model(ConfigRecord)
        self.grb = GroupResourceBinding.objects.create(
            group=self.group,
            content_type=ct,
            object_id=self.record.pk,
            role=editor_role,
        )
        self.url = reverse(
            'config_record_access_group_revoke',
            kwargs={'pk': self.record.pk, 'gid': self.group.pk}
        )

    def test_admin_can_revoke_group_binding(self):
        self.client.login(username='admin_user2', password='pass')
        resp = self.client.post(self.url)
        self.assertEqual(resp.status_code, 200)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        self.assertFalse(
            GroupResourceBinding.objects.filter(
                group=self.group, content_type=ct, object_id=self.record.pk
            ).exists()
        )

    def test_cannot_revoke_last_admin(self):
        # Make the group binding an Admin binding (only admin path)
        # Remove admin_user's direct binding first so group is the only Admin
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.filter(
            user=self.admin_user, content_type=ct, object_id=self.record.pk
        ).delete()
        admin_role = AccessRole.objects.get(name='Admin')
        self.grb.role = admin_role
        self.grb.save()

        self.client.login(username='admin_user2', password='pass')
        # Admin check: admin_user2 has no binding now but group has admin — user is in group?
        # We need admin_user2 to have admin access to perform the action
        # Add admin_user2 back via the group
        self.group.users.add(self.admin_user)

        resp = self.client.post(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'at least one Admin')
        # Binding should still exist
        self.assertTrue(
            GroupResourceBinding.objects.filter(pk=self.grb.pk).exists()
        )


class ConfigRecordAccessUserAddViewTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4, 'description': 'Admin role'})
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1, 'description': 'Viewer role'})
        AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3, 'description': 'Editor role'})

        self.admin_user = User.objects.create_user(username='admin_user3', password='pass')
        self.viewer_user = User.objects.create_user(username='viewer_user3', password='pass')
        self.new_user = User.objects.create_user(username='new_user3', password='pass')

        # Creating the record auto-creates Admin binding for admin_user via post_save signal
        self.record = ConfigRecord.objects.create(
            name='cfg-user-add', format='TOML', created_by=self.admin_user
        )

        # Give viewer_user a Viewer binding
        viewer_role = AccessRole.objects.get(name='Viewer')
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.create(
            user=self.viewer_user,
            content_type=ct,
            object_id=self.record.pk,
            role=viewer_role,
        )

        self.url = reverse('config_record_access_user_add', kwargs={'pk': self.record.pk})

    def test_admin_can_add_user_binding(self):
        self.client.login(username='admin_user3', password='pass')
        editor_role = AccessRole.objects.get(name='Editor')
        resp = self.client.post(self.url, {'user_id': self.new_user.pk, 'role_id': editor_role.pk})
        self.assertEqual(resp.status_code, 200)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        self.assertTrue(
            UserResourceBinding.objects.filter(
                user=self.new_user, content_type=ct, object_id=self.record.pk
            ).exists()
        )

    def test_non_admin_gets_403(self):
        self.client.login(username='viewer_user3', password='pass')
        editor_role = AccessRole.objects.get(name='Editor')
        resp = self.client.post(self.url, {'user_id': self.new_user.pk, 'role_id': editor_role.pk})
        self.assertEqual(resp.status_code, 403)

    def test_duplicate_user_binding_returns_200_with_error(self):
        self.client.login(username='admin_user3', password='pass')
        editor_role = AccessRole.objects.get(name='Editor')
        # First add
        self.client.post(self.url, {'user_id': self.new_user.pk, 'role_id': editor_role.pk})
        # Second add (duplicate)
        resp = self.client.post(self.url, {'user_id': self.new_user.pk, 'role_id': editor_role.pk})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'already has access')


class ConfigRecordAccessUserRevokeViewTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4, 'description': 'Admin role'})
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1, 'description': 'Viewer role'})
        AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3, 'description': 'Editor role'})

        self.admin_user = User.objects.create_user(username='admin_user4', password='pass')
        self.collab_user = User.objects.create_user(username='collab_user4', password='pass')

        # Creating the record auto-creates Admin binding for admin_user via post_save signal
        self.record = ConfigRecord.objects.create(
            name='cfg-user-revoke', format='TOML', created_by=self.admin_user
        )

        # Add collab_user as an editor
        editor_role = AccessRole.objects.get(name='Editor')
        ct = ContentType.objects.get_for_model(ConfigRecord)
        self.collab_binding = UserResourceBinding.objects.create(
            user=self.collab_user,
            content_type=ct,
            object_id=self.record.pk,
            role=editor_role,
        )

    def _revoke_url(self, uid):
        return reverse('config_record_access_user_revoke', kwargs={'pk': self.record.pk, 'uid': uid})

    def test_admin_can_revoke_collaborator(self):
        self.client.login(username='admin_user4', password='pass')
        resp = self.client.post(self._revoke_url(self.collab_user.pk))
        self.assertEqual(resp.status_code, 200)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        self.assertFalse(
            UserResourceBinding.objects.filter(
                user=self.collab_user, content_type=ct, object_id=self.record.pk
            ).exists()
        )

    def test_cannot_revoke_creator_binding(self):
        self.client.login(username='admin_user4', password='pass')
        # Try to revoke admin_user's (creator's) binding
        resp = self.client.post(self._revoke_url(self.admin_user.pk))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'creator')

    def test_cannot_revoke_last_admin(self):
        # Make collab_user the only Admin by:
        # 1. Downgrade admin_user to Viewer
        # 2. Upgrade collab_user to Admin
        ct = ContentType.objects.get_for_model(ConfigRecord)
        viewer_role = AccessRole.objects.get(name='Viewer')
        admin_role = AccessRole.objects.get(name='Admin')

        # Update admin_user binding to Viewer
        UserResourceBinding.objects.filter(
            user=self.admin_user, content_type=ct, object_id=self.record.pk
        ).update(role=viewer_role)

        # Upgrade collab_user to Admin
        self.collab_binding.role = admin_role
        self.collab_binding.save()

        self.client.login(username='collab_user4', password='pass')
        # collab_user is now Admin; try to revoke own binding (last admin)
        resp = self.client.post(self._revoke_url(self.collab_user.pk))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'at least one Admin')
        # Binding should still exist
        self.assertTrue(
            UserResourceBinding.objects.filter(pk=self.collab_binding.pk).exists()
        )
