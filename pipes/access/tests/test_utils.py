# pipes/access/tests/test_utils.py
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import (
    add_group_member,
    create_and_bind_group,
    get_user_role_on_object,
    group_membership_change_blocked_by,
    remove_group_member,
    update_group_member_role,
    user_has_role_on_object,
)
from pipes.catalog.models import Catalog
from pipes.config.models import ConfigRecord


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog(name, user=None):
    return Catalog.objects.create(name=name, created_by=user)


class GetUserRoleTest(TestCase):

    def setUp(self):
        self.viewer = make_role('Viewer', 1)
        self.editor = make_role('Editor', 3)
        self.admin = make_role('Admin', 5)
        self.user = User.objects.create_user(username='u', password='pass')
        self.other = User.objects.create_user(username='o', password='pass')
        # post_save signal auto-creates Admin URB for created_by
        self.record = ConfigRecord.objects.create(name='cfg', format='TOML', created_by=self.user)
        self.ct = ContentType.objects.get_for_model(ConfigRecord)

    def test_returns_none_for_unbound_user(self):
        self.assertIsNone(get_user_role_on_object(self.other, self.record))

    def test_returns_creator_direct_binding_role(self):
        result = get_user_role_on_object(self.user, self.record)
        self.assertEqual(result.level, 5)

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
        self.assertEqual(result.level, 5)

    def test_group_membership_without_binding_gives_no_access(self):
        group = AccessGroup.objects.create(name='unbound')
        GroupMembership.objects.create(user=self.other, group=group, role=self.admin)
        # group not bound to record
        self.assertIsNone(get_user_role_on_object(self.other, self.record))

    def test_user_has_role_on_object_true_when_meets_min(self):
        self.assertTrue(user_has_role_on_object(self.user, self.record, min_level=5))

    def test_user_has_role_on_object_false_when_below_min(self):
        UserResourceBinding.objects.filter(
            user=self.user, content_type=self.ct, object_id=self.record.pk
        ).update(role=self.viewer)
        self.assertFalse(user_has_role_on_object(self.user, self.record, min_level=3))


class CreateAndBindGroupTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='creator', password='pass')
        self.catalog = make_catalog('Cat', user=self.user)

    def test_create_and_bind_group_grants_creator_admin_and_binds_resource(self):
        group = create_and_bind_group(self.user, self.catalog, 'New Team', 'desc')
        self.assertEqual(group.name, 'New Team')
        self.assertTrue(
            GroupMembership.objects.filter(user=self.user, group=group, role__name='Admin').exists()
        )
        ct = ContentType.objects.get_for_model(Catalog)
        self.assertTrue(
            GroupResourceBinding.objects.filter(group=group, content_type=ct, object_id=self.catalog.pk).exists()
        )


class AddGroupMemberTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='member', email='member@example.com', password='pass')
        self.group = AccessGroup.objects.create(name='Team')

    def test_add_group_member_creates_membership(self):
        result = add_group_member(self.group, self.user.email, self.viewer_role.pk)
        self.assertIsNone(result)
        self.assertTrue(
            GroupMembership.objects.filter(group=self.group, user=self.user, role=self.viewer_role).exists()
        )

    def test_add_group_member_duplicate_returns_error_string(self):
        GroupMembership.objects.create(group=self.group, user=self.user, role=self.viewer_role)
        result = add_group_member(self.group, self.user.email, self.admin_role.pk)
        self.assertIsNotNone(result)
        self.assertIsInstance(result, str)

    def test_add_group_member_invalid_user_returns_error_string(self):
        result = add_group_member(self.group, 'nobody@example.com', self.viewer_role.pk)
        self.assertIsNotNone(result)
        self.assertIsInstance(result, str)


class GroupMembershipChangeBlockedByTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.user1 = User.objects.create_user(username='u1', password='pass')
        self.user2 = User.objects.create_user(username='u2', password='pass')
        self.user3 = User.objects.create_user(username='u3', password='pass')
        self.ct = ContentType.objects.get_for_model(Catalog)

    def test_blocked_when_removing_sole_admin_membership(self):
        catalog = make_catalog('Cat')
        group = AccessGroup.objects.create(name='G')
        GroupMembership.objects.create(user=self.user1, group=group, role=self.admin_role)
        GroupResourceBinding.objects.create(group=group, content_type=self.ct, object_id=catalog.pk)

        result = group_membership_change_blocked_by(group, self.user1.pk, new_role=None)
        self.assertEqual(result, catalog)

    def test_not_blocked_when_another_admin_membership_remains_in_same_group(self):
        catalog = make_catalog('Cat')
        group = AccessGroup.objects.create(name='G')
        GroupMembership.objects.create(user=self.user1, group=group, role=self.admin_role)
        GroupMembership.objects.create(user=self.user2, group=group, role=self.admin_role)
        GroupResourceBinding.objects.create(group=group, content_type=self.ct, object_id=catalog.pk)

        result = group_membership_change_blocked_by(group, self.user1.pk, new_role=None)
        self.assertIsNone(result)

    def test_not_blocked_when_catalog_has_a_separate_userresourcebinding_admin(self):
        catalog = make_catalog('Cat')
        group = AccessGroup.objects.create(name='G')
        GroupMembership.objects.create(user=self.user1, group=group, role=self.admin_role)
        GroupResourceBinding.objects.create(group=group, content_type=self.ct, object_id=catalog.pk)
        UserResourceBinding.objects.create(
            user=self.user3, content_type=self.ct, object_id=catalog.pk, role=self.admin_role,
        )

        result = group_membership_change_blocked_by(group, self.user1.pk, new_role=None)
        self.assertIsNone(result)

    def test_blocked_resource_identified_when_group_bound_to_two_resources(self):
        catalog_a = make_catalog('CatA')
        catalog_b = make_catalog('CatB')
        group = AccessGroup.objects.create(name='G')
        GroupMembership.objects.create(user=self.user1, group=group, role=self.admin_role)
        GroupResourceBinding.objects.create(group=group, content_type=self.ct, object_id=catalog_a.pk)
        GroupResourceBinding.objects.create(group=group, content_type=self.ct, object_id=catalog_b.pk)
        # catalog_b has separate admin coverage, independent of the group membership being changed
        UserResourceBinding.objects.create(
            user=self.user3, content_type=self.ct, object_id=catalog_b.pk, role=self.admin_role,
        )

        result = group_membership_change_blocked_by(group, self.user1.pk, new_role=None)
        self.assertEqual(result, catalog_a)

    def test_role_change_away_from_admin_is_checked_same_as_removal(self):
        catalog = make_catalog('Cat')
        group = AccessGroup.objects.create(name='G')
        GroupMembership.objects.create(user=self.user1, group=group, role=self.admin_role)
        GroupResourceBinding.objects.create(group=group, content_type=self.ct, object_id=catalog.pk)

        result = group_membership_change_blocked_by(group, self.user1.pk, new_role=self.viewer_role)
        self.assertEqual(result, catalog)

    def test_role_change_to_admin_or_unrelated_change_never_blocks(self):
        catalog = make_catalog('Cat')
        group = AccessGroup.objects.create(name='G')
        GroupMembership.objects.create(user=self.user1, group=group, role=self.viewer_role)
        GroupResourceBinding.objects.create(group=group, content_type=self.ct, object_id=catalog.pk)

        # promoting the only member to Admin can only add coverage, never remove it
        result = group_membership_change_blocked_by(group, self.user1.pk, new_role=self.admin_role)
        self.assertIsNone(result)

        # an unrelated change (Admin -> Admin) when another Admin also covers the resource
        GroupMembership.objects.filter(group=group, user=self.user1).update(role=self.admin_role)
        GroupMembership.objects.create(user=self.user2, group=group, role=self.admin_role)
        result = group_membership_change_blocked_by(group, self.user1.pk, new_role=self.admin_role)
        self.assertIsNone(result)


class RemoveGroupMemberTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.user1 = User.objects.create_user(username='u1', password='pass')
        self.user2 = User.objects.create_user(username='u2', password='pass')
        self.ct = ContentType.objects.get_for_model(Catalog)

    def test_remove_group_member_happy_path(self):
        catalog = make_catalog('Cat')
        group = AccessGroup.objects.create(name='G')
        GroupMembership.objects.create(user=self.user1, group=group, role=self.admin_role)
        GroupMembership.objects.create(user=self.user2, group=group, role=self.admin_role)
        GroupResourceBinding.objects.create(group=group, content_type=self.ct, object_id=catalog.pk)

        result = remove_group_member(group, self.user1.pk)
        self.assertIsNone(result)
        self.assertFalse(GroupMembership.objects.filter(group=group, user=self.user1).exists())

    def test_remove_group_member_blocked_path(self):
        catalog = make_catalog('Cat')
        group = AccessGroup.objects.create(name='G')
        GroupMembership.objects.create(user=self.user1, group=group, role=self.admin_role)
        GroupResourceBinding.objects.create(group=group, content_type=self.ct, object_id=catalog.pk)

        result = remove_group_member(group, self.user1.pk)
        self.assertIsNotNone(result)
        self.assertIn(str(catalog), result)
        self.assertTrue(GroupMembership.objects.filter(group=group, user=self.user1).exists())


class UpdateGroupMemberRoleTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.user1 = User.objects.create_user(username='u1', password='pass')
        self.user2 = User.objects.create_user(username='u2', password='pass')
        self.ct = ContentType.objects.get_for_model(Catalog)

    def test_update_group_member_role_happy_path(self):
        catalog = make_catalog('Cat')
        group = AccessGroup.objects.create(name='G')
        GroupMembership.objects.create(user=self.user1, group=group, role=self.admin_role)
        GroupMembership.objects.create(user=self.user2, group=group, role=self.admin_role)
        GroupResourceBinding.objects.create(group=group, content_type=self.ct, object_id=catalog.pk)

        result = update_group_member_role(group, self.user1.pk, self.viewer_role.pk)
        self.assertIsNone(result)
        membership = GroupMembership.objects.get(group=group, user=self.user1)
        self.assertEqual(membership.role, self.viewer_role)

    def test_update_group_member_role_blocked_path(self):
        catalog = make_catalog('Cat')
        group = AccessGroup.objects.create(name='G')
        GroupMembership.objects.create(user=self.user1, group=group, role=self.admin_role)
        GroupResourceBinding.objects.create(group=group, content_type=self.ct, object_id=catalog.pk)

        result = update_group_member_role(group, self.user1.pk, self.viewer_role.pk)
        self.assertIsNotNone(result)
        self.assertIn(str(catalog), result)
        membership = GroupMembership.objects.get(group=group, user=self.user1)
        self.assertEqual(membership.role, self.admin_role)


class AddGroupMemberByEmailTests(TestCase):
    def setUp(self):
        self.role = make_role('Viewer', 1)
        self.group = AccessGroup.objects.create(name='Emails')
        self.user = User.objects.create_user(username='em', email='Em.Ail@Example.com', password='pass')

    def test_email_match_is_exact_but_case_insensitive(self):
        self.assertIsNone(add_group_member(self.group, '  em.ail@example.COM ', self.role.pk))
        self.assertTrue(GroupMembership.objects.filter(group=self.group, user=self.user).exists())

    def test_partial_email_does_not_match(self):
        self.assertIsNotNone(add_group_member(self.group, 'em.ail@', self.role.pk))
        self.assertFalse(GroupMembership.objects.filter(group=self.group).exists())

    def test_inactive_user_is_not_found(self):
        self.user.is_active = False
        self.user.save()
        self.assertIsNotNone(add_group_member(self.group, self.user.email, self.role.pk))

    def test_blank_email_returns_error(self):
        self.assertIsNotNone(add_group_member(self.group, '', self.role.pk))
