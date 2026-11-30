"""Regression: controls swapped in by an Attach / Create & Attach must work without a reload.

The Manage page swaps only `#section-access-<key>` (htmx `hx-select`) after an attach or
create; the response's other markup is discarded. A Detach button in the swapped panel that
targets a Bootstrap modal rendered outside the panel therefore points at nothing for a group
attached after page load, and Bootstrap throws
"Cannot read properties of undefined (reading 'backdrop')".
"""
from bs4 import BeautifulSoup
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import Client, TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding
from pipes.catalog.models import CatalogGroup
from pipes.catalog.tests.test_catalog_collaborator_views import (
    make_catalog, make_catalog_group, make_role,
)


class SwappedAccessPanelTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_superuser('su', 'su@example.org', 'pass')
        self.catalog = make_catalog('Cat', user=self.user)
        self.catalog_group = make_catalog_group(self.catalog, 'Group A')
        self.team = AccessGroup.objects.create(name='team')
        GroupMembership.objects.create(group=self.team, user=self.user, role=self.admin_role)
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.user)
        self.page_url = reverse('catalog_detail', args=[self.catalog.pk])
        self.add_url = reverse(
            'catalog_group_access_group_add', args=[self.catalog.pk, self.catalog_group.pk])
        self.create_url = reverse(
            'catalog_group_access_group_create', args=[self.catalog.pk, self.catalog_group.pk])

    def _page(self):
        return BeautifulSoup(self.client.get(self.page_url).content, 'html.parser')

    def _token_for(self, page, url):
        form = page.find('form', attrs={'hx-post': url})
        return form.find('input', attrs={'name': 'csrfmiddlewaretoken'})['value']

    def _attach(self, data=None, url=None):
        """POST like the browser: token from the rendered form; returns (page_before, panel)."""
        page = self._page()
        url = url or self.add_url
        data = data if data is not None else {'group_id': self.team.pk}
        response = self.client.post(url, {
            **data, '_render': 'inline', 'csrfmiddlewaretoken': self._token_for(page, url),
        })
        self.assertEqual(response.status_code, 200)
        soup = BeautifulSoup(response.content, 'html.parser')
        panel = soup.find('div', id=lambda i: i and i.startswith('section-access-'))
        self.assertIsNotNone(panel)
        return page, panel

    def _assert_targets_resolve(self, page, panel):
        panel_ids = {el['id'] for el in panel.find_all(id=True)}
        page_ids = {el['id'] for el in page.find_all(id=True)}
        targets = [b['data-bs-target'].lstrip('#') for b in panel.find_all(attrs={'data-bs-target': True})]
        self.assertTrue(targets)
        unresolved = [t for t in targets if t not in page_ids | panel_ids]
        self.assertEqual(unresolved, [])

    def test_attached_group_controls_resolve_without_reload(self):
        page, panel = self._attach()
        self._assert_targets_resolve(page, panel)

    def test_created_group_controls_resolve_without_reload(self):
        page, panel = self._attach(data={'name': 'Brand New'}, url=self.create_url)
        self._assert_targets_resolve(page, panel)

    def test_newly_attached_group_can_be_detached_from_the_swapped_panel(self):
        _, panel = self._attach()
        ct = ContentType.objects.get_for_model(CatalogGroup)
        revoke_url = reverse(
            'catalog_group_access_group_revoke',
            args=[self.catalog.pk, self.catalog_group.pk, self.team.pk],
        )
        form = panel.find('form', attrs={'hx-post': revoke_url})
        self.assertIsNotNone(form, 'the swapped panel must carry its own detach form')
        token = form.find('input', attrs={'name': 'csrfmiddlewaretoken'})['value']
        response = self.client.post(
            revoke_url, {'csrfmiddlewaretoken': token, '_render': 'inline'})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(GroupResourceBinding.objects.filter(
            group=self.team, content_type=ct, object_id=self.catalog_group.pk).exists())
