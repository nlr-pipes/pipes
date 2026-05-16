# pipes/access/tests/test_utils.py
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
