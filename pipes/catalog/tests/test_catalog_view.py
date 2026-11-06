from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogItem
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog_entity(kind, name, user=None):
    e = Entity.objects.create(family='default', kind=kind, name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'description': 'desc'},
    )
    return e, ev


def make_item(entity, entity_version, user=None):
    return CatalogItem.objects.create(
        entity=entity, entity_version=entity_version, created_by=user,
    )


def make_catalog(name, is_public=False, items=None, user=None, approved_public=True):
    cat = Catalog.objects.create(name=name, is_public=is_public, created_by=user)
    if items:
        cat.items.set(items)
        for item in items:
            CatalogCurationItem.objects.update_or_create(
                catalog=cat, item=item,
                defaults={'status': CatalogCurationItem.Status.CURATED},
            )
            CatalogItem.objects.filter(pk=item.pk).update(approved_public=approved_public)
    return cat


class CatalogViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.url = reverse('mycatalog')
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_page_loads_for_anonymous(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_page_loads_for_logged_in_user(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_anonymous_sees_only_items_in_public_catalog(self):
        e, ev = make_catalog_entity('catalog_model', 'pub_model')
        item = make_item(e, ev)
        make_catalog('Public Cat', is_public=True, items=[item])

        e2, ev2 = make_catalog_entity('catalog_model', 'priv_model')
        item2 = make_item(e2, ev2)
        make_catalog('Private Cat', is_public=False, items=[item2])

        response = self.client.get(self.url)
        pks = [i.pk for i in response.context['recent_catalog_models']]
        self.assertIn(item.pk, pks)
        self.assertNotIn(item2.pk, pks)

    def test_anonymous_cannot_see_unlisted_item(self):
        e, ev = make_catalog_entity('catalog_model', 'unlisted')
        item = make_item(e, ev)  # no catalog

        response = self.client.get(self.url)
        pks = [i.pk for i in response.context['recent_catalog_models']]
        self.assertNotIn(item.pk, pks)

    def test_user_sees_item_in_public_catalog(self):
        e, ev = make_catalog_entity('catalog_model', 'pub')
        item = make_item(e, ev)
        make_catalog('Public', is_public=True, items=[item])

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [i.pk for i in response.context['recent_catalog_models']]
        self.assertIn(item.pk, pks)

    def test_user_sees_item_via_direct_catalog_binding(self):
        e, ev = make_catalog_entity('catalog_model', 'priv')
        item = make_item(e, ev)
        cat = make_catalog('Private', is_public=False, items=[item])
        ct = ContentType.objects.get_for_model(Catalog)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=cat.pk, role=self.admin_role,
        )

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [i.pk for i in response.context['recent_catalog_models']]
        self.assertIn(item.pk, pks)

    def test_user_sees_item_via_group_catalog_binding(self):
        e, ev = make_catalog_entity('catalog_model', 'grp')
        item = make_item(e, ev)
        cat = make_catalog('GroupCat', is_public=False, items=[item])
        group = AccessGroup.objects.create(name='Team')
        GroupMembership.objects.create(user=self.user, group=group, role=self.admin_role)
        ct = ContentType.objects.get_for_model(Catalog)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=cat.pk)

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [i.pk for i in response.context['recent_catalog_models']]
        self.assertIn(item.pk, pks)

    def test_unlisted_item_not_visible_even_via_entity_binding(self):
        """An item in no Catalog has no CatalogCurationItem row to be curated
        in, so curated_only=True excludes it entirely — even for its own
        publisher, who would otherwise see it via entity-level binding."""
        e, ev = make_catalog_entity('catalog_model', 'mine')
        item = make_item(e, ev, user=self.user)  # no catalog
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [i.pk for i in response.context['recent_catalog_models']]
        self.assertNotIn(item.pk, pks)

    def test_user_cannot_see_unlisted_item_without_binding(self):
        e, ev = make_catalog_entity('catalog_model', 'hidden')
        make_item(e, ev)  # no catalog, no binding

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [i.pk for i in response.context['recent_catalog_models']]
        self.assertEqual(len([pk for pk in pks if pk]), 0)

    def test_context_has_stat_counts(self):
        e, ev = make_catalog_entity('catalog_model', 'm1')
        item1 = make_item(e, ev)
        e2, ev2 = make_catalog_entity('catalog_dataset', 'd1')
        item2 = make_item(e2, ev2)
        make_catalog('Public', is_public=True, items=[item1, item2])

        response = self.client.get(self.url)
        self.assertEqual(response.context['total_models'], 1)
        self.assertEqual(response.context['total_datasets'], 1)
        self.assertEqual(response.context['total_entries'], 2)
