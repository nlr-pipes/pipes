from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog(name, is_public=False, user=None):
    return Catalog.objects.create(name=name, is_public=is_public, created_by=user)


def bind_user_as_admin(user, catalog):
    admin_role = make_role('Admin', 5)
    ct = ContentType.objects.get_for_model(Catalog)
    UserResourceBinding.objects.get_or_create(
        user=user, content_type=ct, object_id=catalog.pk,
        defaults={'role': admin_role},
    )


def make_catalog_item(name, kind='catalog_model', user=None):
    e = Entity.objects.create(family='default', kind=kind, name=name, created_by=user)
    ev = EntityVersion.objects.create(entity=e, version=1, is_current=True, metadata={'name': name})
    return CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user,
                                      status=CatalogItem.Status.CURATED)


class CatalogDetailViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='owner', password='pass')
        self.other = User.objects.create_user(username='stranger', password='pass')
        self.catalog = make_catalog('MyCatalog', is_public=False, user=self.user)
        bind_user_as_admin(self.user, self.catalog)
        self.url = reverse('catalog_detail', args=[self.catalog.pk])

    def test_login_required(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_owner_can_access(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_unauthorized_user_gets_404(self):
        self.client.force_login(self.other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 404)

    def test_public_catalog_visible_to_any_user(self):
        pub = make_catalog('PubCat', is_public=True)
        url = reverse('catalog_detail', args=[pub.pk])
        self.client.force_login(self.other)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_is_admin_true_for_owner(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertTrue(response.context['is_admin'])

    def test_is_admin_false_for_other(self):
        pub = make_catalog('PubCat2', is_public=True)
        url = reverse('catalog_detail', args=[pub.pk])
        self.client.force_login(self.other)
        response = self.client.get(url)
        self.assertFalse(response.context['is_admin'])

    def test_groups_with_items_in_context(self):
        item = make_catalog_item('ModelA', user=self.user)
        self.catalog.items.add(item)
        group = CatalogGroup.objects.create(catalog=self.catalog, name='GroupA', order=1)
        group.items.add(item)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        gwi = response.context['groups_with_items']
        self.assertEqual(len(gwi), 1)
        self.assertEqual(gwi[0]['group'], group)
        self.assertIn(item, gwi[0]['items'])

    def test_ungrouped_items_in_context(self):
        item = make_catalog_item('ModelB', user=self.user)
        self.catalog.items.add(item)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertIn(item, response.context['ungrouped_items'])

    def test_all_visible_items_in_context(self):
        item = make_catalog_item('ModelC', user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=item.entity.pk,
            role=self.admin_role,
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertIn(item, response.context['all_visible_items'])
