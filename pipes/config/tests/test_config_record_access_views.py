# pipes/configs/tests/test_config_record_access_views.py
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.config.models import ConfigRecord


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ConfigRecordAccessGroupAddViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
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
        self.group = AccessGroup.objects.create(name='Test Group')
        GroupMembership.objects.create(user=self.admin_user, group=self.group, role=self.admin_role)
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

    def test_panel_keeps_simple_attach_detach_layout(self):
        # ADR 0021: ConfigRecord collaborator panels stay on the original layout.
        self.client.login(username='admin_user', password='pass')
        resp = self.client.post(self.url, {'group_id': self.group.pk})
        content = resp.content.decode()
        self.assertIn('Add a Group', content)
        self.assertIn('Groups with Access', content)
        self.assertIn('<th scope="col">Group</th>', content)
        self.assertNotIn('Attach Existing Group', content)
        self.assertNotIn('Create &amp; Attach Group', content)
        self.assertNotIn('Unbind group', content)


class ConfigRecordAccessGroupRevokeViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        make_role('Editor', 3)
        self.admin_user = User.objects.create_user(username='admin_user2', password='pass')
        self.record = ConfigRecord.objects.create(name='cfg-group-revoke', format='TOML', created_by=self.admin_user)
        self.group = AccessGroup.objects.create(name='Test Group 2')
        GroupMembership.objects.create(user=self.admin_user, group=self.group, role=self.admin_role)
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
        # Remove admin_user's direct URB; Admin access comes only via group membership (created in setUp)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.filter(user=self.admin_user, content_type=ct, object_id=self.record.pk).delete()
        self.client.login(username='admin_user2', password='pass')
        resp = self.client.post(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'at least one Admin')
        self.assertTrue(GroupResourceBinding.objects.filter(pk=self.grb.pk).exists())


class ConfigRecordToEntityMirrorTest(TestCase):
    """Granting/revoking a group on a catalog_model/catalog_dataset ConfigRecord
    mirrors the same change onto the Entity(ies) it produced."""

    def setUp(self):
        from pipes.domain.models import Entity

        self.admin_role = make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='admin_user3', password='pass')
        self.record = ConfigRecord.objects.create(
            name='cfg-catalog-mirror', format='TOML', created_by=self.admin_user,
            context_kind='catalog_model',
        )
        self.entity = Entity.objects.create(family='default', kind='catalog_model', name='m1', created_by=self.admin_user)
        self.record.entities.add(self.entity)
        self.group = AccessGroup.objects.create(name='Mirror Group')
        GroupMembership.objects.create(user=self.admin_user, group=self.group, role=self.admin_role)
        self.add_url = reverse('config_record_access_group_add', kwargs={'pk': self.record.pk})

    def test_add_group_on_config_record_mirrors_to_entity(self):
        self.client.login(username='admin_user3', password='pass')
        self.client.post(self.add_url, {'group_id': self.group.pk})
        from pipes.domain.models import Entity
        ct_entity = ContentType.objects.get_for_model(Entity)
        self.assertTrue(GroupResourceBinding.objects.filter(
            group=self.group, content_type=ct_entity, object_id=self.entity.pk
        ).exists())

    def test_revoke_group_on_config_record_mirrors_to_entity(self):
        self.client.login(username='admin_user3', password='pass')
        self.client.post(self.add_url, {'group_id': self.group.pk})
        revoke_url = reverse('config_record_access_group_revoke', kwargs={'pk': self.record.pk, 'gid': self.group.pk})
        self.client.post(revoke_url)
        from pipes.domain.models import Entity
        ct_entity = ContentType.objects.get_for_model(Entity)
        self.assertFalse(GroupResourceBinding.objects.filter(
            group=self.group, content_type=ct_entity, object_id=self.entity.pk
        ).exists())

    def test_non_catalog_config_does_not_mirror(self):
        from pipes.domain.models import Entity
        record = ConfigRecord.objects.create(
            name='cfg-non-catalog', format='TOML', created_by=self.admin_user,
            context_kind='project',
        )
        entity = Entity.objects.create(family='default', kind='project', name='p1', created_by=self.admin_user)
        record.entities.add(entity)
        self.client.login(username='admin_user3', password='pass')
        add_url = reverse('config_record_access_group_add', kwargs={'pk': record.pk})
        self.client.post(add_url, {'group_id': self.group.pk})
        ct_entity = ContentType.objects.get_for_model(Entity)
        self.assertFalse(GroupResourceBinding.objects.filter(
            group=self.group, content_type=ct_entity, object_id=entity.pk
        ).exists())


class UserCollaboratorURLsRemovedTest(TestCase):
    def test_config_record_access_user_add_url_does_not_exist(self):
        from django.urls import NoReverseMatch
        with self.assertRaises(NoReverseMatch):
            reverse('config_record_access_user_add', kwargs={'pk': 1})

    def test_config_record_access_user_revoke_url_does_not_exist(self):
        from django.urls import NoReverseMatch
        with self.assertRaises(NoReverseMatch):
            reverse('config_record_access_user_revoke', kwargs={'pk': 1, 'uid': 1})
