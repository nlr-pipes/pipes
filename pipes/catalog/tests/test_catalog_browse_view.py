from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole
from pipes.accounts.models import User
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem
from pipes.domain.models import Entity, EntityVersion
from pipes.family.models import Family


def _make_user(email, superuser=False):
    u = User.objects.create_user(username=email, email=email, password='pw')
    if superuser:
        u.is_superuser = True
        u.is_staff = True
        u.save()
    return u


def _make_catalog_item(family, kind, name, user):
    entity = Entity.objects.create(family=family, kind=kind, name=name)
    ev = EntityVersion.objects.create(entity=entity, version=1, metadata={'name': name})
    item = CatalogItem.objects.create(entity=entity, entity_version=ev, created_by=user)
    return item


class CatalogBrowseViewTests(TestCase):
    def setUp(self):
        self.family = Family.objects.get_or_create(name='default')[0]
        # Ensure Admin role exists so bind_catalog_creator signal fires correctly.
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        self.owner = _make_user('owner@example.com')
        self.other = _make_user('other@example.com')

        # Signal bind_catalog_creator auto-creates Admin UserResourceBinding for created_by user.
        self.catalog = Catalog.objects.create(name='Test Cat', is_public=False, created_by=self.owner)

        self.item1 = _make_catalog_item(self.family, 'catalog_model', 'ModelA', self.owner)
        self.item2 = _make_catalog_item(self.family, 'catalog_dataset', 'DatasetB', self.owner)
        self.catalog.items.add(self.item1, self.item2)

        self.group = CatalogGroup.objects.create(catalog=self.catalog, name='Group1', order=1)
        self.group.items.add(self.item1)

        self.url = reverse('catalog_browse', args=[self.catalog.pk])

    def test_redirects_anonymous(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/login', resp['Location'])

    def test_404_for_non_visible_catalog(self):
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 404)

    def test_owner_can_browse(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)

    def test_context_keys_present(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertIn('catalog', resp.context)
        self.assertIn('groups_with_items', resp.context)
        self.assertIn('ungrouped_items', resp.context)
        self.assertIn('is_admin', resp.context)
        self.assertIn('view_mode', resp.context)
        self.assertTrue(resp.context['right_sidebar_hidden'])

    def test_groups_with_items_structure(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        gw = resp.context['groups_with_items']
        self.assertEqual(len(gw), 1)
        self.assertEqual(gw[0]['group'], self.group)
        self.assertIn(self.item1, gw[0]['items'])

    def test_ungrouped_items(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        ungrouped = list(resp.context['ungrouped_items'])
        self.assertIn(self.item2, ungrouped)
        self.assertNotIn(self.item1, ungrouped)

    def test_view_mode_default_grid(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertEqual(resp.context['view_mode'], 'grid')

    def test_view_mode_grid(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url + '?view=grid')
        self.assertEqual(resp.context['view_mode'], 'grid')

    def test_is_admin_true_for_owner(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertTrue(resp.context['is_admin'])

    def test_is_admin_false_for_viewer(self):
        # Make catalog public so other user can see it
        self.catalog.is_public = True
        self.catalog.save()
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.context['is_admin'])

    def test_public_catalog_visible_to_logged_in_non_member(self):
        self.catalog.is_public = True
        self.catalog.save()
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)

    def test_admin_sees_curation_button(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertTrue(resp.context['is_curator'])
        self.assertContains(resp, 'Curation')

    def test_curator_sees_curation_button(self):
        from django.contrib.contenttypes.models import ContentType

        from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding

        AccessRole.objects.get_or_create(name='Curator', defaults={'level': 4})
        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='Totally Normal Team Name')
        GroupResourceBinding.objects.create(
            group=group, content_type=ContentType.objects.get_for_model(Catalog), object_id=self.catalog.pk,
        )
        GroupMembership.objects.create(user=self.other, group=group, role=curator_role)

        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertTrue(resp.context['is_curator'])
        self.assertContains(resp, 'Curation')

    def test_plain_viewer_does_not_see_curation_button(self):
        self.catalog.is_public = True
        self.catalog.save()
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertFalse(resp.context['is_curator'])
        self.assertNotContains(resp, 'Curation')
