from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.project.models import Project


def make_project(name, created_by):
    return Project.objects.create(
        metadata={
            'name': name,
            'title': name,
            'owner': {'first_name': 'Alice', 'last_name': 'Smith', 'email': 'a@b.com'},
            'scheduled_start': '2024-01-01',
            'scheduled_end': '2024-12-31',
        },
        created_by=created_by,
    )


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectListRBACTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.other = User.objects.create_user(username='u2', password='pass')
        self.url = reverse('project_list')

    def test_unauthenticated_redirects_to_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])

    def test_user_sees_only_projects_they_have_direct_binding_on(self):
        p_mine = make_project('mine', self.user)
        p_other = make_project('other', self.other)
        ct = ContentType.objects.get_for_model(Project)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=p_mine.pk, role=self.admin_role
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        pks = [p.pk for p in response.context['projects']]
        self.assertIn(p_mine.pk, pks)
        self.assertNotIn(p_other.pk, pks)

    def test_user_sees_project_via_group_binding(self):
        project = make_project('shared', self.other)
        group = AccessGroup.objects.create(name='Team')
        GroupMembership.objects.create(user=self.user, group=group, role=self.viewer_role)
        ct = ContentType.objects.get_for_model(Project)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=project.pk)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [p.pk for p in response.context['projects']]
        self.assertIn(project.pk, pks)

    def test_superuser_sees_all_projects(self):
        make_project('p1', self.user)
        make_project('p2', self.other)
        super_user = User.objects.create_superuser(username='admin', password='pass', email='a@a.com')
        self.client.force_login(super_user)
        response = self.client.get(self.url)
        self.assertEqual(len(list(response.context['projects'])), 2)


class ProjectListCollaboratorCountTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='owner', password='pass')
        ct = ContentType.objects.get_for_model(Project)
        self.project = make_project('collab-test', self.user)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.admin_role
        )
        self.url = reverse('project_list')
        self.client.force_login(self.user)

    def test_collaborator_count_is_zero_when_no_groups_bound(self):
        response = self.client.get(self.url)
        project = next(p for p in response.context['projects'] if p.pk == self.project.pk)
        self.assertEqual(project.collaborator_count, 0)

    def test_collaborator_count_reflects_distinct_members_across_groups(self):
        u2 = User.objects.create_user(username='u2', password='pass')
        u3 = User.objects.create_user(username='u3', password='pass')
        g1 = AccessGroup.objects.create(name='G1')
        g2 = AccessGroup.objects.create(name='G2')
        GroupMembership.objects.create(user=u2, group=g1, role=self.viewer_role)
        GroupMembership.objects.create(user=u3, group=g1, role=self.viewer_role)
        GroupMembership.objects.create(user=u2, group=g2, role=self.viewer_role)
        ct = ContentType.objects.get_for_model(Project)
        GroupResourceBinding.objects.create(group=g1, content_type=ct, object_id=self.project.pk)
        GroupResourceBinding.objects.create(group=g2, content_type=ct, object_id=self.project.pk)
        response = self.client.get(self.url)
        project = next(p for p in response.context['projects'] if p.pk == self.project.pk)
        self.assertEqual(project.collaborator_count, 2)
