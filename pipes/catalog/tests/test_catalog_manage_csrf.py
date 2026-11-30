"""Regression: the Manage page's access bars must render a CSRF token in every hx-post form.

The access partials are included with ``only``, which isolates the template context. A
``{% csrf_token %}`` inside an isolated include renders nothing unless ``csrf_token`` is
passed in explicitly, so the first Attach / Create & Attach / member / invitation / detach
POST from the page is rejected by CsrfViewMiddleware with 403 (the view is never reached).
Django's test client skips CSRF checks by default, so these tests enforce them and submit
the token exactly as the browser would.
"""
import re

from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import Client, TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding
from pipes.catalog.models import Catalog
from pipes.catalog.tests.test_catalog_collaborator_views import (
    make_catalog, make_catalog_group, make_role,
)

FORM_RE = re.compile(r'<form[^>]*hx-post="([^"]+)"[^>]*>(.*?)</form>', re.S)
TOKEN_RE = re.compile(r'name="csrfmiddlewaretoken" value="([^"]+)"')


class CatalogManageAccessCsrfTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_superuser('su', 'su@example.org', 'pass')
        self.catalog = make_catalog('Cat', user=self.user)
        self.catalog_group = make_catalog_group(self.catalog, 'Group A')
        self.team = AccessGroup.objects.create(name='team')
        GroupMembership.objects.create(group=self.team, user=self.user, role=self.admin_role)
        GroupResourceBinding.objects.create(
            group=self.team, content_type=ContentType.objects.get_for_model(Catalog),
            object_id=self.catalog.pk,
        )
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.user)

    def _forms(self):
        response = self.client.get(reverse('catalog_detail', args=[self.catalog.pk]))
        self.assertEqual(response.status_code, 200)
        return {
            url: body for url, body in FORM_RE.findall(response.content.decode())
            if url.startswith('/catalogs/')
        }

    def test_every_access_form_carries_a_csrf_token(self):
        forms = self._forms()
        self.assertTrue(forms)
        missing = [url for url, body in forms.items() if not TOKEN_RE.search(body)]
        self.assertEqual(missing, [])

    def _post_from_rendered_form(self, url_name, args, data):
        url = reverse(url_name, args=args)
        token = TOKEN_RE.search(self._forms()[url]).group(1)
        return self.client.post(url, {**data, 'csrfmiddlewaretoken': token, '_render': 'inline'})

    def test_group_level_attach_with_rendered_token(self):
        response = self._post_from_rendered_form(
            'catalog_group_access_group_add', [self.catalog.pk, self.catalog_group.pk],
            {'group_id': self.team.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(GroupResourceBinding.objects.filter(
            group=self.team, content_type=ContentType.objects.get_for_model(type(self.catalog_group)),
            object_id=self.catalog_group.pk,
        ).exists())

    def test_group_level_create_and_attach_with_rendered_token(self):
        response = self._post_from_rendered_form(
            'catalog_group_access_group_create', [self.catalog.pk, self.catalog_group.pk],
            {'name': 'Brand New'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(AccessGroup.objects.filter(name='Brand New').exists())

    def test_catalog_level_and_ungrouped_forms_with_rendered_token(self):
        for url_name, args, data in [
            ('catalog_access_group_create', [self.catalog.pk], {'name': 'Cat Level'}),
            ('catalog_ungrouped_access_group_create', [self.catalog.pk], {'name': 'Ungrouped Level'}),
        ]:
            with self.subTest(url_name):
                response = self._post_from_rendered_form(url_name, args, data)
                self.assertEqual(response.status_code, 200)
