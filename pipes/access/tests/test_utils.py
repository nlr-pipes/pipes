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

    def test_returns_group_role_when_no_direct_binding(self):
        group = AccessGroup.objects.create(name='grp', created_by=self.user)
        group.users.add(self.other)
        GroupResourceBinding.objects.create(
            group=group, content_type=self.ct,
            object_id=self.record.pk, role=self.editor_role
        )
        result = get_user_role_on_object(self.other, self.record)
        self.assertEqual(result.name, 'Editor')
