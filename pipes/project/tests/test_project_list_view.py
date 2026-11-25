from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.domain.models import Entity, EntityVersion
from pipes.family.models import Family


def make_entity(family, kind, name, user=None):
    e = Entity.objects.create(family=family, kind=kind, name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name, 'title': name + ' title',
            'owner': {'first_name': 'Alice', 'last_name': 'Smith', 'email': 'a@b.com'},
            'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
        },
    )
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectListViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.other = User.objects.create_user(username='u2', password='pass')
        self.url = reverse('project_list')
        Family.objects.get_or_create(name='default', defaults={'display_name': 'Default'})

    def test_unauthenticated_redirects(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])

    def test_user_sees_only_entities_with_direct_binding(self):
        e_mine = make_entity('default', 'project', 'mine', self.user)
        e_other = make_entity('default', 'project', 'other', self.other)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e_mine.pk, role=self.admin_role
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        pks = [e.pk for e in response.context['entities']]
        self.assertIn(e_mine.pk, pks)
        self.assertNotIn(e_other.pk, pks)

    def test_user_sees_entity_via_group_binding(self):
        entity = make_entity('default', 'project', 'shared', self.other)
        group = AccessGroup.objects.create(name='Team')
        GroupMembership.objects.create(user=self.user, group=group, role=self.viewer_role)
        ct = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=entity.pk)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [e.pk for e in response.context['entities']]
        self.assertIn(entity.pk, pks)

    def test_superuser_sees_all(self):
        make_entity('default', 'project', 'p1', self.user)
        make_entity('default', 'project', 'p2', self.other)
        su = User.objects.create_superuser(username='admin', password='pass', email='a@a.com')
        self.client.force_login(su)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(list(response.context['entities'])), 2)

    def test_filters_by_family_and_kind(self):
        e_proj = make_entity('default', 'project', 'proj', self.user)
        e_phase = make_entity('default', 'project_run', 'phase', self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e_proj.pk, role=self.admin_role
        )
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e_phase.pk, role=self.admin_role
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [e.pk for e in response.context['entities']]
        self.assertIn(e_proj.pk, pks)
        self.assertNotIn(e_phase.pk, pks)
