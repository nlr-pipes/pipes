from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import CatalogEntry
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog_dataset_entry(name, is_public=True, user=None):
    e = Entity.objects.create(family='default', kind='catalog_dataset', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name,
            'version': '1.0.0',
            'description': f'Description of {name}',
            'data_format': 'parquet',
            'location': {'system': 'nrel_hpc', 'path': '/data/test'},
        },
    )
    entry = CatalogEntry.objects.create(
        entity=e, entity_version=ev, catalog_version=1,
        is_public=is_public, published_by=user,
    )
    return e, ev, entry


class CatalogDatasetDetailViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.other = User.objects.create_user(username='u2', password='pass')

    def _bind(self, user, entity):
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=user, content_type=ct, object_id=entity.pk, role=self.admin_role,
        )

    def test_page_loads_for_authorized_user(self):
        e, ev, entry = make_catalog_dataset_entry('d1', is_public=False, user=self.user)
        self._bind(self.user, e)
        self.client.force_login(self.user)
        url = reverse('catalog_dataset_detail', kwargs={'pk': entry.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_public_entry_loads_for_any_logged_in_user(self):
        _, _, entry = make_catalog_dataset_entry('pub', is_public=True)
        self.client.force_login(self.other)
        url = reverse('catalog_dataset_detail', kwargs={'pk': entry.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_private_entry_returns_404_for_unauthorized(self):
        _, _, entry = make_catalog_dataset_entry('priv', is_public=False)
        self.client.force_login(self.other)
        url = reverse('catalog_dataset_detail', kwargs={'pk': entry.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_anonymous_redirects_to_login(self):
        _, _, entry = make_catalog_dataset_entry('pub', is_public=True)
        url = reverse('catalog_dataset_detail', kwargs={'pk': entry.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])

    def test_context_has_required_keys(self):
        _, _, entry = make_catalog_dataset_entry('pub', is_public=True)
        self.client.force_login(self.user)
        url = reverse('catalog_dataset_detail', kwargs={'pk': entry.pk})
        response = self.client.get(url)
        self.assertIn('entry', response.context)
        self.assertIn('entity', response.context)
        self.assertIn('meta', response.context)
        self.assertIn('source_configs', response.context)

    def test_admin_can_delete(self):
        e, _, entry = make_catalog_dataset_entry('to_delete', is_public=False, user=self.user)
        self._bind(self.user, e)
        self.client.force_login(self.user)
        url = reverse('catalog_dataset_delete', kwargs={'pk': entry.pk})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Entity.objects.filter(pk=e.pk).exists())

    def test_non_admin_cannot_delete(self):
        e, _, entry = make_catalog_dataset_entry('nodelete', is_public=True)
        viewer_role = make_role('Viewer', 1)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.other, content_type=ct, object_id=e.pk, role=viewer_role,
        )
        self.client.force_login(self.other)
        url = reverse('catalog_dataset_delete', kwargs={'pk': entry.pk})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Entity.objects.filter(pk=e.pk).exists())
