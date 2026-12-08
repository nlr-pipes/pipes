from django.test import TestCase
from django.urls import reverse

from pipes.catalog.models import CatalogItem, CatalogItemStatus
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)

S = CatalogItemStatus


class MoveGroupTests(TestCase):
    def setUp(self):
        from pipes.family.models import Family
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'})
        make_roles()
        self.admin = make_user('move_admin')
        self.curator = make_user('move_curator')
        self.other_curator = make_user('move_other_curator')
        self.entity_owner = make_user('move_owner')
        self.catalog = make_catalog('Cat Move', admin=self.admin)
        self.group_a = make_group(self.catalog, 'Group A')
        self.group_b = make_group(self.catalog, 'Group B')
        bind(self.curator, self.catalog, 'Curator')
        bind(self.other_curator, self.group_b, 'Curator')
        self.master = make_master('move_m1', owner=self.entity_owner)
        self.item = make_catalog_item(
            self.catalog, self.master, status=S.VERSION_CURATED, approved_public=True,
            group=self.group_a)

    def move_url(self, item=None):
        item = item or self.item
        return reverse('catalog_item_move_group', kwargs={'pk': item.catalog_id, 'item_pk': item.pk})

    def test_admin_moves_item_to_another_group(self):
        self.client.force_login(self.admin)
        resp = self.client.post(self.move_url(), {'group_id': self.group_b.pk})
        self.assertRedirects(resp, reverse('catalog_detail', kwargs={'pk': self.catalog.pk}))
        item = CatalogItem.objects.get(pk=self.item.pk)
        self.assertEqual(item.group, self.group_b)

    def test_catalog_wide_curator_moves_item_to_ungrouped(self):
        self.client.force_login(self.curator)
        self.client.post(self.move_url(), {})
        item = CatalogItem.objects.get(pk=self.item.pk)
        self.assertIsNone(item.group)

    def test_move_does_not_change_status_or_approved_public(self):
        self.client.force_login(self.admin)
        self.client.post(self.move_url(), {'group_id': self.group_b.pk})
        item = CatalogItem.objects.get(pk=self.item.pk)
        self.assertEqual(item.status, S.VERSION_CURATED)
        self.assertTrue(item.approved_public)
        self.assertEqual(item.live_metadata, self.item.live_metadata)

    def test_curator_scoped_to_a_different_group_forbidden(self):
        # other_curator curates group_b only; self.item lives in group_a.
        self.client.force_login(self.other_curator)
        resp = self.client.post(self.move_url(), {'group_id': self.group_b.pk})
        self.assertEqual(resp.status_code, 403)
        item = CatalogItem.objects.get(pk=self.item.pk)
        self.assertEqual(item.group, self.group_a)

    def test_scoped_curator_can_move_once_item_is_in_their_group(self):
        # other_curator curates group_b; move self.item there first as admin,
        # then other_curator should be able to move it onward from there.
        item_in_b = make_catalog_item(self.catalog, make_master('move_m2'), group=self.group_b)
        self.client.force_login(self.other_curator)
        resp = self.client.post(self.move_url(item_in_b), {})
        self.assertEqual(resp.status_code, 302)
        item_in_b.refresh_from_db()
        self.assertIsNone(item_in_b.group)

    def test_entity_owner_without_curation_role_forbidden(self):
        self.client.force_login(self.entity_owner)
        resp = self.client.post(self.move_url(), {'group_id': self.group_b.pk})
        self.assertEqual(resp.status_code, 403)

    def test_group_from_a_different_catalog_404s_and_leaves_group_unchanged(self):
        other_catalog = make_catalog('Other Cat')
        other_group = make_group(other_catalog, 'Other Group')
        self.client.force_login(self.admin)
        resp = self.client.post(self.move_url(), {'group_id': other_group.pk})
        self.assertEqual(resp.status_code, 404)
        item = CatalogItem.objects.get(pk=self.item.pk)
        self.assertEqual(item.group, self.group_a)

    def test_malformed_group_id_404s(self):
        self.client.force_login(self.admin)
        resp = self.client.post(self.move_url(), {'group_id': 'not-a-number'})
        self.assertEqual(resp.status_code, 404)

    def test_moving_to_same_group_shows_error_message_not_500(self):
        self.client.force_login(self.admin)
        resp = self.client.post(self.move_url(), {'group_id': self.group_a.pk})
        self.assertEqual(resp.status_code, 302)
        item = CatalogItem.objects.get(pk=self.item.pk)
        self.assertEqual(item.group, self.group_a)

    def test_archived_item_shows_error_not_500(self):
        archived_item = make_catalog_item(
            self.catalog, make_master('move_m3'), group=self.group_a, archived=True)
        self.client.force_login(self.admin)
        resp = self.client.post(self.move_url(archived_item), {'group_id': self.group_b.pk})
        self.assertEqual(resp.status_code, 302)
        archived_item.refresh_from_db()
        self.assertEqual(archived_item.group, self.group_a)

    def test_manage_page_shows_move_control_to_scoped_curator_not_just_admin(self):
        self.client.force_login(self.curator)
        resp = self.client.get(reverse('catalog_detail', kwargs={'pk': self.catalog.pk}))
        self.assertContains(resp, self.move_url())

    def test_move_control_has_a_move_button_and_never_submits_on_change(self):
        self.client.force_login(self.admin)
        html = self.client.get(reverse('catalog_detail', kwargs={'pk': self.catalog.pk})).content.decode()
        row = html[html.index('class="catalog-card-move-row"'):]
        row = row[:row.index('</form>')]
        self.assertIn('catalog-card-move-btn', row)
        self.assertIn('>Move</button>', row)
        self.assertNotIn('onchange', row)
