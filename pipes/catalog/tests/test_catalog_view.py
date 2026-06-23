from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.catalog.models import CatalogEntry
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog_entity(kind, name, user=None):
    e = Entity.objects.create(family='default', kind=kind, name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'type': 'Test Type', 'description': 'desc',
                  'version': '1.0', 'location': {}},
    )
    return e, ev


def make_entry(entity, entity_version, catalog_version=1, is_public=False, user=None):
    return CatalogEntry.objects.create(
        entity=entity,
        entity_version=entity_version,
        catalog_version=catalog_version,
        is_public=is_public,
        published_by=user,
    )


class CatalogViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.url = reverse('catalog')
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_page_loads_for_anonymous(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_page_loads_for_logged_in_user(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_anonymous_sees_only_public_entries(self):
        e, ev = make_catalog_entity('catalog_model', 'pub_model')
        pub = make_entry(e, ev, catalog_version=1, is_public=True)
        e2, ev2 = make_catalog_entity('catalog_model', 'priv_model')
        priv = make_entry(e2, ev2, catalog_version=1, is_public=False)

        response = self.client.get(self.url)
        pks = [entry.pk for entry in response.context['recent_catalog_models']]
        self.assertIn(pub.pk, pks)
        self.assertNotIn(priv.pk, pks)

    def test_user_sees_public_and_rbac_entries(self):
        # public model — visible
        e_pub, ev_pub = make_catalog_entity('catalog_model', 'pub')
        pub_entry = make_entry(e_pub, ev_pub, catalog_version=1, is_public=True)

        # private model bound to user directly — visible
        e_priv, ev_priv = make_catalog_entity('catalog_model', 'priv')
        priv_entry = make_entry(e_priv, ev_priv, catalog_version=1, is_public=False)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e_priv.pk, role=self.admin_role,
        )

        # private model with no binding — NOT visible
        e_hidden, ev_hidden = make_catalog_entity('catalog_model', 'hidden')
        hidden_entry = make_entry(e_hidden, ev_hidden, catalog_version=1, is_public=False)

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [entry.pk for entry in response.context['recent_catalog_models']]
        self.assertIn(pub_entry.pk, pks)
        self.assertIn(priv_entry.pk, pks)
        self.assertNotIn(hidden_entry.pk, pks)

    def test_context_has_stat_counts(self):
        e, ev = make_catalog_entity('catalog_model', 'm1')
        make_entry(e, ev, catalog_version=1, is_public=True)
        e2, ev2 = make_catalog_entity('catalog_dataset', 'd1')
        make_entry(e2, ev2, catalog_version=1, is_public=True)

        response = self.client.get(self.url)
        self.assertEqual(response.context['total_models'], 1)
        self.assertEqual(response.context['total_datasets'], 1)
        self.assertEqual(response.context['total_entries'], 2)

    def test_user_sees_entry_via_group_binding(self):
        e, ev = make_catalog_entity('catalog_model', 'group_model')
        entry = make_entry(e, ev, catalog_version=1, is_public=False)
        group = AccessGroup.objects.create(name='CatalogTeam')
        GroupMembership.objects.create(user=self.user, group=group, role=self.admin_role)
        ct = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=e.pk)

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [entry_.pk for entry_ in response.context['recent_catalog_models']]
        self.assertIn(entry.pk, pks)
