from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class CatalogCreateViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.user = User.objects.create_user(username='creator', password='pass')
        self.url = reverse('catalog_create')

    def test_login_required(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_get_renders_form(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'New Catalog')

    def test_post_creates_catalog(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {
            'name': 'My Catalog',
            'description': 'A test catalog',
            'is_public': '',
        })
        self.assertEqual(Catalog.objects.filter(name='My Catalog').count(), 1)

    def test_post_creates_admin_binding(self):
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Bound Catalog', 'description': ''})
        catalog = Catalog.objects.get(name='Bound Catalog')
        ct = ContentType.objects.get_for_model(Catalog)
        binding = UserResourceBinding.objects.filter(
            user=self.user, content_type=ct, object_id=catalog.pk
        ).select_related('role').first()
        self.assertIsNotNone(binding)
        self.assertEqual(binding.role.level, 4)

    def test_post_redirects_to_detail(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {'name': 'Redirect Catalog', 'description': ''})
        catalog = Catalog.objects.get(name='Redirect Catalog')
        # CatalogDetailView is a stub (Task 4) — skip following the redirect
        self.assertRedirects(response, reverse('catalog_detail', args=[catalog.pk]),
                             fetch_redirect_response=False)

    def test_post_missing_name_shows_error(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {'name': '', 'description': ''})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'required')

    def test_new_catalog_is_private_by_default(self):
        self.client.force_login(self.user)
        # No Public checkbox on the create form — catalogs are always created
        # private; publishing a catalog is a separate workflow (defined later).
        self.client.post(self.url, {'name': 'Private Cat', 'description': '', 'is_public': 'on'})
        catalog = Catalog.objects.get(name='Private Cat')
        self.assertFalse(catalog.is_public)
