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
            'title': 'Test',
            'owner': {'first_name': 'Alice', 'last_name': 'Smith', 'email': 'a@b.com'},
            'scheduled_start': '2024-01-01',
            'scheduled_end': '2024-12-31',
        },
        created_by=created_by,
    )


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectOverviewContextTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Project)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.admin_role
        )
        self.url = reverse('project_overview', kwargs={'pk': self.project.pk})
        self.client.login(username='u1', password='pass')

    def test_is_admin_true_for_admin_user(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['is_admin'])

    def test_is_admin_false_for_viewer(self):
        viewer = User.objects.create_user(username='viewer', password='pass')
        ct = ContentType.objects.get_for_model(Project)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.project.pk, role=self.viewer_role
        )
        self.client.login(username='viewer', password='pass')
        response = self.client.get(self.url)
        self.assertFalse(response.context['is_admin'])

    def test_group_bindings_in_context(self):
        group = AccessGroup.objects.create(name='Alpha')
        ct = ContentType.objects.get_for_model(Project)
        GroupResourceBinding.objects.create(
            group=group, content_type=ct, object_id=self.project.pk
        )
        response = self.client.get(self.url)
        names = [gb.group.name for gb in response.context['group_bindings']]
        self.assertEqual(names, ['Alpha'])

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_unauthorized_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.login(username='other', password='pass')
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_collaborator_rows_include_group_members(self):
        group = AccessGroup.objects.create(name='Beta')
        viewer_role = make_role('Viewer', 1)
        member = User.objects.create_user(username='member', password='pass')
        GroupMembership.objects.create(user=member, group=group, role=viewer_role)
        ct = ContentType.objects.get_for_model(Project)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=self.project.pk)
        response = self.client.get(self.url)
        emails = [row['user'].email for row in response.context['collaborator_rows']]
        self.assertIn(member.email, emails)
