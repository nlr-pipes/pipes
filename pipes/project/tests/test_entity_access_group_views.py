from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.domain.models import Entity, EntityVersion


def make_entity(user=None):
    e = Entity.objects.create(family='default', kind='project', name='Test', created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': 'Test', 'title': '',
            'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'},
            'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
        },
    )
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class EntityAccessGroupAddViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.entity = make_entity(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.entity.pk, role=self.admin_role
        )
        self.group = AccessGroup.objects.create(name='Team A')
        GroupMembership.objects.create(user=self.user, group=self.group, role=self.admin_role)
        self.url = reverse('entity_access_group_add', kwargs={'pk': self.entity.pk})
        self.client.force_login(self.user)

    def test_add_group_creates_binding(self):
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 200)
        ct = ContentType.objects.get_for_model(Entity)
        self.assertTrue(
            GroupResourceBinding.objects.filter(
                group=self.group, content_type=ct, object_id=self.entity.pk
            ).exists()
        )

    def test_add_duplicate_returns_error(self):
        ct = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.entity.pk
        )
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertContains(response, 'already has access')

    def test_panel_keeps_simple_attach_detach_layout(self):
        # ADR 0021: Entity collaborator panels stay on the original layout — no
        # "+ New Group"/"Attach Existing Group" two-action or inline-membership UI.
        response = self.client.post(self.url, {'group_id': self.group.pk})
        content = response.content.decode()
        self.assertIn('Add a Group', content)
        self.assertIn('Groups with Access', content)
        self.assertIn('<th scope="col">Group</th>', content)
        self.assertNotIn('Attach Existing Group', content)
        self.assertNotIn('Create &amp; Attach Group', content)
        self.assertNotIn('Unbind group', content)

    def test_non_admin_forbidden(self):
        viewer = User.objects.create_user(username='viewer', password='pass')
        viewer_role = make_role('Viewer', 1)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.entity.pk, role=viewer_role
        )
        self.client.force_login(viewer)
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 403)


class EntityAccessGroupRevokeViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.entity = make_entity(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.entity.pk, role=self.admin_role
        )
        self.group = AccessGroup.objects.create(name='Team A')
        GroupMembership.objects.create(user=self.user, group=self.group, role=self.admin_role)
        self.binding = GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.entity.pk
        )
        self.url = reverse('entity_access_group_revoke', kwargs={'pk': self.entity.pk, 'gid': self.group.pk})
        self.client.force_login(self.user)

    def test_revoke_deletes_binding(self):
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(GroupResourceBinding.objects.filter(pk=self.binding.pk).exists())

    def test_non_admin_forbidden(self):
        viewer = User.objects.create_user(username='viewer', password='pass')
        viewer_role = make_role('Viewer', 1)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.entity.pk, role=viewer_role
        )
        self.client.force_login(viewer)
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 403)

    def test_revoke_blocked_when_last_admin(self):
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.filter(content_type=ct, object_id=self.entity.pk).delete()
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Cannot revoke')
        self.assertTrue(GroupResourceBinding.objects.filter(pk=self.binding.pk).exists())

    def test_revoke_succeeds_when_another_admin_group_exists(self):
        # Create a second group with an admin member and bind it to the entity
        admin_role = make_role('Admin', 5)
        second_group = AccessGroup.objects.create(name='Team B')
        second_user = User.objects.create_user(username='admin2', password='pass')
        GroupMembership.objects.create(user=second_user, group=second_group, role=admin_role)
        ct = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(group=second_group, content_type=ct, object_id=self.entity.pk)
        # Now revoke self.group (Team A) — should succeed because Team B is still an admin
        UserResourceBinding.objects.filter(content_type=ct, object_id=self.entity.pk).delete()
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(GroupResourceBinding.objects.filter(pk=self.binding.pk).exists())


class EntityToConfigRecordMirrorTest(TestCase):
    """Granting/revoking a group on the Entity for a catalog_model/catalog_dataset
    mirrors the same change onto the ConfigRecord(s) that produced it."""

    def setUp(self):
        from pipes.config.models import ConfigRecord

        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='u2', password='pass')
        self.entity = Entity.objects.create(family='default', kind='catalog_model', name='m1', created_by=self.user)
        ct_entity = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct_entity, object_id=self.entity.pk, role=self.admin_role,
        )
        self.record = ConfigRecord.objects.create(
            name='cfg-entity-mirror', format='TOML', created_by=self.user,
            context_kind='catalog_model',
        )
        self.record.entities.add(self.entity)
        self.group = AccessGroup.objects.create(name='Team C')
        GroupMembership.objects.create(user=self.user, group=self.group, role=self.admin_role)
        self.add_url = reverse('entity_access_group_add', kwargs={'pk': self.entity.pk})
        self.client.force_login(self.user)

    def test_add_group_on_entity_mirrors_to_config_record(self):
        from pipes.config.models import ConfigRecord

        self.client.post(self.add_url, {'group_id': self.group.pk})
        ct_record = ContentType.objects.get_for_model(ConfigRecord)
        self.assertTrue(GroupResourceBinding.objects.filter(
            group=self.group, content_type=ct_record, object_id=self.record.pk
        ).exists())

    def test_revoke_group_on_entity_mirrors_to_config_record(self):
        from pipes.config.models import ConfigRecord

        self.client.post(self.add_url, {'group_id': self.group.pk})
        revoke_url = reverse('entity_access_group_revoke', kwargs={'pk': self.entity.pk, 'gid': self.group.pk})
        self.client.post(revoke_url)
        ct_record = ContentType.objects.get_for_model(ConfigRecord)
        self.assertFalse(GroupResourceBinding.objects.filter(
            group=self.group, content_type=ct_record, object_id=self.record.pk
        ).exists())

    def test_non_catalog_entity_does_not_mirror(self):
        from pipes.config.models import ConfigRecord

        entity = Entity.objects.create(family='default', kind='project', name='p1', created_by=self.user)
        ct_entity = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct_entity, object_id=entity.pk, role=self.admin_role,
        )
        record = ConfigRecord.objects.create(
            name='cfg-non-catalog-2', format='TOML', created_by=self.user,
            context_kind='project',
        )
        record.entities.add(entity)
        add_url = reverse('entity_access_group_add', kwargs={'pk': entity.pk})
        self.client.post(add_url, {'group_id': self.group.pk})
        ct_record = ContentType.objects.get_for_model(ConfigRecord)
        self.assertFalse(GroupResourceBinding.objects.filter(
            group=self.group, content_type=ct_record, object_id=record.pk
        ).exists())


class EntityAccessGroupSuperuserTest(TestCase):
    """A superuser manages an entity's collaborators without holding any binding."""

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.owner = User.objects.create_user(username='owner', password='pass')
        self.superuser = User.objects.create_superuser(username='root', email='root@example.com', password='pass')
        self.entity = make_entity(self.owner)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.owner, content_type=ct, object_id=self.entity.pk, role=self.admin_role
        )
        self.group = AccessGroup.objects.create(name='Team S')
        self.other_group = AccessGroup.objects.create(name='Team T')
        GroupResourceBinding.objects.create(group=self.other_group, content_type=ct, object_id=self.entity.pk)
        GroupMembership.objects.create(user=self.owner, group=self.other_group, role=self.admin_role)
        self.client.force_login(self.superuser)

    def test_superuser_can_attach_group(self):
        url = reverse('entity_access_group_add', kwargs={'pk': self.entity.pk})
        response = self.client.post(url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 200)
        ct = ContentType.objects.get_for_model(Entity)
        self.assertTrue(GroupResourceBinding.objects.filter(
            group=self.group, content_type=ct, object_id=self.entity.pk).exists())

    def test_superuser_can_revoke_group(self):
        ct = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(group=self.group, content_type=ct, object_id=self.entity.pk)
        url = reverse('entity_access_group_revoke', kwargs={'pk': self.entity.pk, 'gid': self.group.pk})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(GroupResourceBinding.objects.filter(
            group=self.group, content_type=ct, object_id=self.entity.pk).exists())

    def test_user_has_role_on_object_is_true_for_superuser_at_every_level(self):
        from pipes.access.utils import user_has_role_on_object
        self.assertTrue(user_has_role_on_object(self.superuser, self.entity, min_level=5))

    def test_inactive_superuser_gets_no_bypass(self):
        from pipes.access.utils import user_has_role_on_object
        self.superuser.is_active = False
        self.superuser.save()
        self.assertFalse(user_has_role_on_object(self.superuser, self.entity, min_level=1))
