from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.project.models import Project


def make_project(created_by):
    return Project.objects.create(
        metadata={
            'name': 'Test Project',
            'title': '',
            'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'},
            'scheduled_start': '2024-01-01',
            'scheduled_end': '2024-12-31',
        },
        created_by=created_by,
    )


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectAccessGroupAddViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Project)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.admin_role
        )
        self.group = AccessGroup.objects.create(name='Team A')
        GroupMembership.objects.create(user=self.user, group=self.group, role=self.admin_role)
        self.url = reverse('project_access_group_add', kwargs={'pk': self.project.pk})
        self.client.login(username='u1', password='pass')

    def test_add_group_creates_binding(self):
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 200)
        ct = ContentType.objects.get_for_model(Project)
        self.assertTrue(
            GroupResourceBinding.objects.filter(
                group=self.group, content_type=ct, object_id=self.project.pk
            ).exists()
        )

    def test_add_duplicate_group_returns_error(self):
        ct = ContentType.objects.get_for_model(Project)
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.project.pk
        )
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'already has access')

    def test_non_admin_forbidden(self):
        viewer = User.objects.create_user(username='viewer', password='pass')
        viewer_role = make_role('Viewer', 1)
        ct = ContentType.objects.get_for_model(Project)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.project.pk, role=viewer_role
        )
        self.client.login(username='viewer', password='pass')
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 403)


class ProjectAccessGroupRevokeViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Project)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.admin_role
        )
        self.group = AccessGroup.objects.create(name='Team A')
        GroupMembership.objects.create(user=self.user, group=self.group, role=self.admin_role)
        self.binding = GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.project.pk
        )
        self.url = reverse('project_access_group_revoke', kwargs={'pk': self.project.pk, 'gid': self.group.pk})
        self.client.login(username='u1', password='pass')

    def test_revoke_deletes_binding(self):
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(GroupResourceBinding.objects.filter(pk=self.binding.pk).exists())

    def test_non_admin_forbidden(self):
        viewer = User.objects.create_user(username='viewer', password='pass')
        viewer_role = make_role('Viewer', 1)
        ct = ContentType.objects.get_for_model(Project)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.project.pk, role=viewer_role
        )
        self.client.login(username='viewer', password='pass')
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 403)

    def test_revoke_blocked_when_last_admin(self):
        # Remove the direct URB so the group binding is the only source of admin access
        from django.contrib.contenttypes.models import ContentType
        from pipes.project.models import Project
        ct = ContentType.objects.get_for_model(Project)
        from pipes.access.models import UserResourceBinding
        UserResourceBinding.objects.filter(
            content_type=ct, object_id=self.project.pk
        ).delete()
        # Now the only admin coverage is via the group binding — revoking it must be blocked
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Cannot revoke')
        self.assertTrue(
            GroupResourceBinding.objects.filter(pk=self.binding.pk).exists()
        )
