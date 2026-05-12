from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from pipes.access.models import AccessGroup, AccessRole, GroupResourceBinding, UserResourceBinding
from pipes.project.models import Project


def make_user(username):
    return User.objects.create_user(username=username, password='testpass', email=f'{username}@example.com')


def make_role(name, level):
    return AccessRole.objects.create(name=name, level=level)


def make_project(user):
    return Project.objects.create(
        created_by=user,
        metadata={
            'name': 'Test Project',
            'owner': {'first_name': 'Test', 'last_name': 'User', 'email': 'test@example.com'},
            'scheduled_start': '2026-01-01',
            'scheduled_end': '2026-12-31',
        }
    )


class AccessGroupTest(TestCase):
    def test_users_many_to_many_no_through(self):
        """AccessGroup.users is a plain M2M — no through model with role."""
        group = AccessGroup.objects.create(name='Team A')
        user = make_user('alice')
        group.users.add(user)
        self.assertIn(user, group.users.all())
        from pipes.access import models as m
        self.assertFalse(hasattr(m, 'GroupMembership'))

    def test_str(self):
        group = AccessGroup.objects.create(name='Team B')
        self.assertEqual(str(group), 'Team B')


class GroupResourceBindingTest(TestCase):
    def setUp(self):
        self.role = make_role('Contributor', 2)
        self.group = AccessGroup.objects.create(name='Modellers')
        self.user = make_user('bob')
        self.group.users.add(self.user)
        self.project = make_project(self.user)
        self.ct = ContentType.objects.get_for_model(Project)

    def test_create_binding_with_role(self):
        binding = GroupResourceBinding.objects.create(
            group=self.group,
            content_type=self.ct,
            object_id=self.project.pk,
            role=self.role,
        )
        self.assertEqual(binding.role.name, 'Contributor')
        self.assertEqual(binding.target, self.project)

    def test_unique_together(self):
        GroupResourceBinding.objects.create(
            group=self.group, content_type=self.ct, object_id=self.project.pk, role=self.role
        )
        from django.db import IntegrityError
        with self.assertRaises(IntegrityError):
            GroupResourceBinding.objects.create(
                group=self.group, content_type=self.ct, object_id=self.project.pk, role=self.role
            )


class UserResourceBindingTest(TestCase):
    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.editor_role = make_role('Editor', 3)
        self.viewer_role = make_role('Viewer', 1)
        self.user = make_user('carol')
        self.project = make_project(self.user)
        self.ct = ContentType.objects.get_for_model(Project)

    def test_create_direct_binding(self):
        binding = UserResourceBinding.objects.create(
            user=self.user,
            content_type=self.ct,
            object_id=self.project.pk,
            role=self.admin_role,
        )
        self.assertEqual(binding.role.level, 4)
        self.assertEqual(binding.target, self.project)

    def test_unique_together(self):
        UserResourceBinding.objects.create(
            user=self.user, content_type=self.ct, object_id=self.project.pk, role=self.admin_role
        )
        from django.db import IntegrityError
        with self.assertRaises(IntegrityError):
            UserResourceBinding.objects.create(
                user=self.user, content_type=self.ct, object_id=self.project.pk, role=self.editor_role
            )


class EffectiveRoleResolutionTest(TestCase):
    """Effective role = highest level across UserResourceBinding + all GroupResourceBindings."""

    def setUp(self):
        self.viewer = make_role('Viewer', 1)
        self.editor = make_role('Editor', 3)
        self.admin = make_role('Admin', 4)
        self.user = make_user('eve')
        self.project = make_project(self.user)
        self.ct = ContentType.objects.get_for_model(Project)

    def _effective_role_level(self, user, content_type, object_id):
        levels = []
        direct = UserResourceBinding.objects.filter(
            user=user, content_type=content_type, object_id=object_id
        ).select_related('role').first()
        if direct:
            levels.append(direct.role.level)
        group_levels = GroupResourceBinding.objects.filter(
            content_type=content_type,
            object_id=object_id,
            group__users=user,
        ).values_list('role__level', flat=True)
        levels.extend(group_levels)
        return max(levels) if levels else None

    def test_direct_binding_only(self):
        UserResourceBinding.objects.create(
            user=self.user, content_type=self.ct, object_id=self.project.pk, role=self.editor
        )
        self.assertEqual(self._effective_role_level(self.user, self.ct, self.project.pk), 3)

    def test_group_binding_only(self):
        group = AccessGroup.objects.create(name='G1')
        group.users.add(self.user)
        GroupResourceBinding.objects.create(
            group=group, content_type=self.ct, object_id=self.project.pk, role=self.viewer
        )
        self.assertEqual(self._effective_role_level(self.user, self.ct, self.project.pk), 1)

    def test_highest_role_wins(self):
        UserResourceBinding.objects.create(
            user=self.user, content_type=self.ct, object_id=self.project.pk, role=self.viewer
        )
        group = AccessGroup.objects.create(name='G2')
        group.users.add(self.user)
        GroupResourceBinding.objects.create(
            group=group, content_type=self.ct, object_id=self.project.pk, role=self.admin
        )
        self.assertEqual(self._effective_role_level(self.user, self.ct, self.project.pk), 4)

    def test_no_binding_returns_none(self):
        other = make_user('frank')
        self.assertIsNone(self._effective_role_level(other, self.ct, self.project.pk))
