from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogItem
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
                                      status=CatalogItem.Status.CURATED)
    return e, ev, item


def make_public_catalog(items, user=None):
    cat = Catalog.objects.create(name='Public', is_public=True, created_by=user)
    cat.items.set(items)
    for item in items:
        CatalogCurationItem.objects.get_or_create(
            catalog=cat, item=item, defaults={'status': item.status},
        )
    return cat


class CatalogModelDetailViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_login_required(self):
        e, ev, item = make_catalog_model_entry('m1', user=self.user)
        make_public_catalog([item])
        url = reverse('catalog_model_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)

    def test_owner_can_view_own_unlisted_item(self):
        e, ev, item = make_catalog_model_entry('m1', user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        url = reverse('catalog_model_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_user_can_view_item_in_public_catalog(self):
        _, _, item = make_catalog_model_entry('pub')
        make_public_catalog([item])
        self.client.force_login(self.user)
        url = reverse('catalog_model_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_user_cannot_view_unlisted_item_without_binding(self):
        _, _, item = make_catalog_model_entry('priv')
        self.client.force_login(self.user)
        url = reverse('catalog_model_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_context_has_meta(self):
        _, _, item = make_catalog_model_entry('pub')
        make_public_catalog([item])
        self.client.force_login(self.user)
        url = reverse('catalog_model_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertIn('meta', response.context)
        self.assertEqual(response.context['meta']['name'], 'pub')

    def test_is_admin_false_for_non_admin(self):
        _, _, item = make_catalog_model_entry('pub')
        make_public_catalog([item])
        self.client.force_login(self.user)
        url = reverse('catalog_model_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertFalse(response.context.get('is_admin', False))

    def test_manage_button_shown_for_admin(self):
        e, _, item = make_catalog_model_entry('m1', user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        url = reverse('catalog_model_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertContains(response, 'Manage')

    def test_manage_button_hidden_for_non_admin(self):
        _, _, item = make_catalog_model_entry('pub')
        make_public_catalog([item])
        self.client.force_login(self.user)
        url = reverse('catalog_model_detail', kwargs={'pk': item.pk})
        response = self.client.get(url)
        self.assertNotContains(response, '>Manage<')

    def test_admin_can_delete(self):
        e, _, item = make_catalog_model_entry('to_delete', user=self.user)
        make_public_catalog([item], user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        url = reverse('catalog_model_delete', kwargs={'pk': item.pk})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(CatalogItem.objects.filter(pk=item.pk).exists())
        self.assertFalse(Entity.objects.filter(pk=e.pk).exists())

    def test_non_admin_cannot_delete(self):
        e, _, item = make_catalog_model_entry('nodelete')
        make_public_catalog([item])
        viewer_role = make_role('Viewer', 1)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=viewer_role,
        )
        self.client.force_login(self.user)
        url = reverse('catalog_model_delete', kwargs={'pk': item.pk})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 403)
