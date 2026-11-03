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


def make_catalog(name, user=None):
    return Catalog.objects.create(name=name, created_by=user)


def bind_user_as_admin(user, catalog):
    admin_role = make_role('Admin', 5)
    ct = ContentType.objects.get_for_model(Catalog)
    UserResourceBinding.objects.get_or_create(
        user=user, content_type=ct, object_id=catalog.pk,
        defaults={'role': admin_role},
    )


def make_item(name, kind='catalog_model'):
    e = Entity.objects.create(family='default', kind=kind, name=name)
    ev = EntityVersion.objects.create(entity=e, version=1, is_current=True, metadata={'name': name})
    return CatalogItem.objects.create(entity=e, entity_version=ev)


class CatalogUpdateViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='admin', password='pass')
        self.other = User.objects.create_user(username='viewer', password='pass')
        self.catalog = make_catalog('Cat', user=self.user)
        bind_user_as_admin(self.user, self.catalog)
        self.url = reverse('catalog_update', args=[self.catalog.pk])

    def test_login_required(self):
        response = self.client.post(self.url, {'name': 'X'})
        self.assertEqual(response.status_code, 302)

    def test_non_admin_gets_403(self):
        self.client.force_login(self.other)
        response = self.client.post(self.url, {'name': 'X'})
        self.assertEqual(response.status_code, 403)

    def test_updates_name_and_description(self):
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Updated', 'description': 'Desc'})
        self.catalog.refresh_from_db()
        self.assertEqual(self.catalog.name, 'Updated')
        self.assertEqual(self.catalog.description, 'Desc')

    def test_updates_is_public(self):
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Cat', 'is_public': 'public'})
        self.catalog.refresh_from_db()
        self.assertTrue(self.catalog.is_public)

    def test_private_radio_value_sets_is_public_false(self):
        self.catalog.is_public = True
        self.catalog.save(update_fields=['is_public'])
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Cat', 'is_public': 'private'})
        self.catalog.refresh_from_db()
        self.assertFalse(self.catalog.is_public)

    def test_adding_item_with_is_public_public_keeps_catalog_public(self):
        """A plain item add/remove submission (catalog-detail.html's
        catalog-edit-form) must carry is_public='public' for an
        already-public catalog to stay public — see the template-level
        regression test in test_catalog_detail_view.py, which asserts the
        form actually renders that value rather than a stale 'on'."""
        self.catalog.is_public = True
        self.catalog.save(update_fields=['is_public'])
        item = make_item('new_item')
        self.client.force_login(self.user)
        self.client.post(self.url, {
            'name': self.catalog.name,
            'is_public': 'public',
            'ungrouped_items': str(item.pk),
        })
        self.catalog.refresh_from_db()
        self.assertTrue(self.catalog.is_public)
        self.assertIn(item, self.catalog.items.all())

    def test_adding_item_with_stale_on_value_does_not_keep_catalog_public(self):
        """Documents the actual bug: before the template fix, catalog-edit-form
        sent is_public='on' for a public catalog (a leftover from the
        pre-radio-redesign checkbox convention). CatalogUpdateView.post()
        only recognizes 'public', so this payload incorrectly flips the
        catalog private — this test pins that this exact payload no longer
        reaches the view in production (enforced by the template test), and
        documents why the view's own strict 'public'-only check is correct
        to keep even though it looks surprising in isolation."""
        self.catalog.is_public = True
        self.catalog.save(update_fields=['is_public'])
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': self.catalog.name, 'is_public': 'on'})
        self.catalog.refresh_from_db()
        self.assertFalse(self.catalog.is_public)

    def test_creates_new_group(self):
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Cat', 'new_group_names': ['NewGroup']})
        self.assertTrue(CatalogGroup.objects.filter(catalog=self.catalog, name='NewGroup').exists())

    def test_renames_existing_group(self):
        group = CatalogGroup.objects.create(catalog=self.catalog, name='OldName', order=1)
        self.client.force_login(self.user)
        self.client.post(self.url, {
            'name': 'Cat',
            'group_ids': [str(group.pk)],
            'group_names': ['NewName'],
        })
        group.refresh_from_db()
        self.assertEqual(group.name, 'NewName')

    def test_deletes_group_not_in_group_ids(self):
        group = CatalogGroup.objects.create(catalog=self.catalog, name='ToDelete', order=1)
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Cat'})
        self.assertFalse(CatalogGroup.objects.filter(pk=group.pk).exists())

    def test_assigns_items_to_group(self):
        item = make_item('ModelA')
        self.catalog.items.add(item)
        group = CatalogGroup.objects.create(catalog=self.catalog, name='G', order=1)
        self.client.force_login(self.user)
        self.client.post(self.url, {
            'name': 'Cat',
            'group_ids': [str(group.pk)],
            'group_names': ['G'],
            f'group_{group.pk}_items': [str(item.pk)],
        })
        self.assertIn(item, group.items.all())

    def test_ungrouped_items_added_to_catalog_items(self):
        item = make_item('ModelB')
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Cat', 'ungrouped_items': [str(item.pk)]})
        self.assertIn(item, self.catalog.items.all())

    def test_redirects_to_detail_on_success(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {'name': 'Cat'})
        self.assertRedirects(response, reverse('catalog_detail', args=[self.catalog.pk]))

    def test_empty_name_returns_400(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {'name': '', 'description': 'Desc'})
        self.assertEqual(response.status_code, 400)
        self.catalog.refresh_from_db()
        self.assertEqual(self.catalog.name, 'Cat')  # Name unchanged

    def test_whitespace_only_name_returns_400(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {'name': '   ', 'description': 'Desc'})
        self.assertEqual(response.status_code, 400)
        self.catalog.refresh_from_db()
        self.assertEqual(self.catalog.name, 'Cat')  # Name unchanged

    def test_deleted_group_items_move_to_ungrouped(self):
        item = make_item('ModelC')
        self.catalog.items.add(item)
        group = CatalogGroup.objects.create(catalog=self.catalog, name='G2', order=1)
        group.items.add(item)
        # Post without group_ids — group is deleted, item stays in catalog
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Cat'})
        self.assertFalse(CatalogGroup.objects.filter(pk=group.pk).exists())
        self.assertIn(item, self.catalog.items.all())

    def test_cannot_add_invisible_item(self):
        """IDOR guard: an Admin on one catalog cannot smuggle in PKs from a private catalog they cannot see."""
        # Create a private catalog with no binding for self.user
        private_cat = make_catalog('Private', user=None)
        item = make_item('HiddenItem')
        private_cat.items.add(item)
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'Cat', 'ungrouped_items': [str(item.pk)]})
        self.catalog.refresh_from_db()
        self.assertNotIn(item, self.catalog.items.all())
