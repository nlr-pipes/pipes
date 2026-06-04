from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_entity_with_milestones(family, kind, name, milestones=None, user=None):
    e = Entity.objects.create(family=family, kind=kind, name=name, created_by=user)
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


class EntityAttributeListViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.other = User.objects.create_user(username='u2', password='pass')
        self.url = reverse(
            'entity_attribute_list',
            kwargs={'family': 'default', 'kind': 'project', 'attr': 'milestones'},
        )

    def test_requires_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])

    def test_empty_when_no_entities(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['items'], [])

    def test_returns_only_accessible_entities(self):
        milestones = [{'name': 'M1', 'date': '2026-01-01', 'description': 'First'}]
        e_mine = make_entity_with_milestones('default', 'project', 'Mine', milestones, self.user)
        e_other = make_entity_with_milestones('default', 'project', 'Other', milestones, self.other)

        ct = ContentType.objects.get_for_model(Entity)
        # Only bind e_mine to self.user
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e_mine.pk, role=self.admin_role
        )

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        entity_pks = {item['entity_pk'] for item in response.context['items']}
        self.assertIn(e_mine.pk, entity_pks)
        self.assertNotIn(e_other.pk, entity_pks)

    def test_attr_extraction_from_metadata(self):
        milestones = [
            {'name': 'M1', 'date': '2026-01-01', 'description': 'First milestone'},
            {'name': 'M2', 'date': '2026-06-01', 'description': 'Second milestone'},
        ]
        entity = make_entity_with_milestones('default', 'project', 'Test Project', milestones, self.user)

        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=entity.pk, role=self.admin_role
        )

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        items = response.context['items']

        # Two milestone items extracted
        self.assertEqual(len(items), 2)

        # Each item has entity_pk and entity_name attached
        for item in items:
            self.assertEqual(item['entity_pk'], entity.pk)
            self.assertEqual(item['entity_name'], 'Test Project')

        # Items sorted by date
        dates = [item['date'] for item in items]
        self.assertEqual(dates, sorted(dates))

        # Item data keys are correct
        self.assertIn('name', items[0])
        self.assertIn('description', items[0])
        self.assertEqual(items[0]['name'], 'M1')
        self.assertEqual(items[1]['name'], 'M2')

    def test_context_contains_family_kind_attr(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['family'], 'default')
        self.assertEqual(response.context['kind'], 'project')
        self.assertEqual(response.context['attr'], 'milestones')

    def test_no_version_entity_skipped(self):
        # Entity with no EntityVersion — should not appear in items
        entity = Entity.objects.create(
            family='default', kind='project', name='No Version', created_by=self.user
        )
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=entity.pk, role=self.admin_role
        )

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['items'], [])

    def test_group_binding_grants_access(self):
        """User with group binding can see attribute items."""
        entity = Entity.objects.create(family='default', kind='project', name='Group Project', created_by=self.other)
        EntityVersion.objects.create(
            entity=entity,
            version=1,
            is_current=True,
            metadata={'name': 'Group Project', 'milestones': [{'name': 'GM1', 'date': '2026-03-01'}]},
        )
        group = AccessGroup.objects.create(name='Test Group')
        GroupMembership.objects.create(group=group, user=self.user, role=self.admin_role)
        ct = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=entity.pk)

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        items = response.context['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['name'], 'GM1')
