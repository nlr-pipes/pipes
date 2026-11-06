from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_project(name, milestones=None, user=None):
    e = Entity.objects.create(family='default', kind='project', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e,
        version=1,
        is_current=True,
        metadata={
            'name': name,
            'title': name + ' Title',
            'milestones': milestones or [],
        },
    )
    return e


class ProjectMilestoneListViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.other = User.objects.create_user(username='u2', password='pass')
        self.url = reverse('project_milestone_list')

    def _bind(self, user, entity):
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=user, content_type=ct, object_id=entity.pk, role=self.admin_role,
        )

    def test_requires_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])

    def test_empty_when_no_entities(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['upcoming'], [])
        self.assertEqual(response.context['completed'], [])

    def test_returns_only_accessible_entities(self):
        milestones = [{'name': 'M1', 'date': '2099-01-01', 'description': 'Future'}]
        e_mine = make_project('Mine', milestones, self.user)
        e_other = make_project('Other', milestones, self.other)
        self._bind(self.user, e_mine)

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        all_pks = {m['entity_pk'] for m in response.context['upcoming'] + response.context['completed']}
        self.assertIn(e_mine.pk, all_pks)
        self.assertNotIn(e_other.pk, all_pks)

    def test_splits_upcoming_and_completed(self):
        milestones = [
            {'name': 'Past', 'date': '2000-01-01', 'description': 'Done'},
            {'name': 'Future', 'date': '2099-01-01', 'description': 'Ahead'},
        ]
        entity = make_project('Test Project', milestones, self.user)
        self._bind(self.user, entity)

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(len(response.context['upcoming']), 1)
        self.assertEqual(response.context['upcoming'][0]['name'], 'Future')
        self.assertEqual(len(response.context['completed']), 1)
        self.assertEqual(response.context['completed'][0]['name'], 'Past')

    def test_date_normalized_to_yyyy_mm_dd(self):
        milestones = [{'name': 'M1', 'date': '2099-06-15T00:00:00', 'description': ''}]
        entity = make_project('Proj', milestones, self.user)
        self._bind(self.user, entity)

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.context['upcoming'][0]['date'], '2099-06-15')

    def test_sorted_by_date(self):
        milestones = [
            {'name': 'B', 'date': '2099-06-01', 'description': ''},
            {'name': 'A', 'date': '2099-03-01', 'description': ''},
        ]
        entity = make_project('Proj', milestones, self.user)
        self._bind(self.user, entity)

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        names = [m['name'] for m in response.context['upcoming']]
        self.assertEqual(names, ['A', 'B'])

    def test_no_version_entity_skipped(self):
        entity = Entity.objects.create(family='default', kind='project', name='No Version', created_by=self.user)
        self._bind(self.user, entity)

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.context['upcoming'], [])
        self.assertEqual(response.context['completed'], [])

    def test_group_binding_grants_access(self):
        milestones = [{'name': 'GM1', 'date': '2099-03-01', 'description': ''}]
        entity = make_project('Group Project', milestones, self.other)
        group = AccessGroup.objects.create(name='Test Group')
        GroupMembership.objects.create(group=group, user=self.user, role=self.admin_role)
        ct = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=entity.pk)

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(len(response.context['upcoming']), 1)
        self.assertEqual(response.context['upcoming'][0]['name'], 'GM1')
