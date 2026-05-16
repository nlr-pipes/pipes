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
