from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.domain.models import Entity, EntityVersion, EntityRelationship


def make_entity(user=None):
    e = Entity.objects.create(family='default', kind='project', name='Test', created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': 'Test', 'title': 'Test Title',
            'owner': {'first_name': 'Alice', 'last_name': 'Smith', 'email': 'a@b.com'},
            'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
        },
    )
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectOverviewViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.entity = make_entity(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.entity.pk, role=self.admin_role
        )
        self.url = reverse('project_overview', kwargs={'pk': self.entity.pk})
        self.client.force_login(self.user)

    def test_returns_200(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_is_admin_true_for_admin_user(self):
        response = self.client.get(self.url)
        self.assertTrue(response.context['is_admin'])

    def test_is_admin_false_for_viewer(self):
        viewer = User.objects.create_user(username='viewer', password='pass')
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.entity.pk, role=self.viewer_role
        )
        self.client.force_login(viewer)
        response = self.client.get(self.url)
        self.assertFalse(response.context['is_admin'])

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_unauthorized_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.force_login(other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_collaborator_rows_include_group_members(self):
        group = AccessGroup.objects.create(name='Beta')
        member = User.objects.create_user(username='member', password='pass')
        GroupMembership.objects.create(user=member, group=group, role=self.viewer_role)
        ct = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=self.entity.pk)
        response = self.client.get(self.url)
        emails = [row['user'].email for row in response.context['collaborator_rows']]
        self.assertIn(member.email, emails)

    def _make_run(self, name, scheduled_start='2024-02-01', scheduled_end='2024-06-30'):
        run = Entity.objects.create(
            family='default', kind='project_run', name=name, created_by=self.user
        )
        EntityVersion.objects.create(
            entity=run, version=1, is_current=True,
            metadata={
                'name': name,
                'description': f'Description of {name}',
                'scheduled_start': scheduled_start,
                'scheduled_end': scheduled_end,
            },
        )
        EntityRelationship.objects.create(
            source=self.entity, target=run, label='runs', created_by=self.user
        )
        return run

    def _make_model(self, name, run_entity):
        model = Entity.objects.create(
            family='default', kind='model', name=name, created_by=self.user
        )
        EntityVersion.objects.create(
            entity=model, version=1, is_current=True,
            metadata={'name': name, 'description': '', 'type': 'Capacity Expansion',
                      'modeling_team': 'team1', 'scheduled_start': '2024-02-01',
                      'scheduled_end': '2024-05-31'},
        )
        EntityRelationship.objects.create(
            source=run_entity, target=model, label='requires', created_by=self.user
        )
        return model

    def test_overview_no_runs_shows_zero_count(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['project_runs_count'], 0)

    def test_overview_shows_project_runs_count(self):
        self._make_run('run_1')
        self._make_run('run_2')
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['project_runs_count'], 2)

    def test_overview_no_runs_shows_empty_message(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'No project runs yet.')

    def test_overview_with_runs_shows_view_all_link(self):
        self._make_run('run_x')
        response = self.client.get(self.url)
        self.assertContains(response, 'View all')
        self.assertContains(response, reverse('project_run_list', kwargs={'pk': self.entity.pk}))

    def test_overview_admin_gets_descendants_by_kind(self):
        from django.core.management import call_command
        call_command('sync_families', verbosity=0)
        run = self._make_run('run_1')
        self._make_model('reeds', run)
        response = self.client.get(self.url)
        self.assertIn('descendants_by_kind', response.context)
        dby_kind = response.context['descendants_by_kind']
        self.assertIn('Project Runs', dby_kind)
        self.assertEqual(len(dby_kind['Project Runs']), 1)
        self.assertEqual(dby_kind['Project Runs'][0]['name'], 'run_1')

    def test_overview_viewer_has_no_descendants_by_kind(self):
        viewer = User.objects.create_user(username='viewer2', password='pass')
        ct = ContentType.objects.get_for_model(Entity)
        from pipes.access.models import AccessRole, UserResourceBinding
        viewer_role, _ = AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.entity.pk, role=viewer_role
        )
        self.client.force_login(viewer)
        response = self.client.get(self.url)
        self.assertNotIn('descendants_by_kind', response.context)
