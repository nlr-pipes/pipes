from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
from pipes.catalog.models import Catalog, CatalogItem
from pipes.catalog.utils import get_user_role_on_catalog_item, get_visible_catalog_items
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog_model_entry(name, user=None):
    e = Entity.objects.create(family='default', kind='catalog_model', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'type': 'Capacity Expansion', 'description': 'desc',
                  'requirements': {}, 'other': {}},
    )
    item = CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user,
                                      status=CatalogItem.Status.UNCURATED)
    return e, ev, item


class GetUserRoleOnCatalogItemEntityGroupBindingTest(TestCase):
    """GroupResourceBinding on the underlying Entity must grant a role on the CatalogItem."""

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.entity, _, self.item = make_catalog_model_entry('m1')
        self.group = AccessGroup.objects.create(name='Team A')
        GroupMembership.objects.create(user=self.user, group=self.group, role=self.admin_role)

    def test_group_binding_on_entity_grants_role(self):
        ct_entity = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct_entity, object_id=self.entity.pk,
        )
        role = get_user_role_on_catalog_item(self.user, self.item)
        self.assertIsNotNone(role)
        self.assertEqual(role.level, 5)

    def test_no_binding_returns_none(self):
        role = get_user_role_on_catalog_item(self.user, self.item)
        self.assertIsNone(role)


class GetVisibleCatalogItemsEntityGroupBindingTest(TestCase):
    """GroupResourceBinding on the underlying Entity must make the item visible."""

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.entity, _, self.item = make_catalog_model_entry('m1')
        self.group = AccessGroup.objects.create(name='Team A')
        GroupMembership.objects.create(user=self.user, group=self.group, role=self.admin_role)

    def test_group_binding_on_entity_makes_item_visible(self):
        ct_entity = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct_entity, object_id=self.entity.pk,
        )
        visible = get_visible_catalog_items(self.user, 'catalog_model', curated_only=False)
        self.assertIn(self.item, visible)

    def test_without_binding_item_not_visible(self):
        visible = get_visible_catalog_items(self.user, 'catalog_model', curated_only=False)
        self.assertNotIn(self.item, visible)
