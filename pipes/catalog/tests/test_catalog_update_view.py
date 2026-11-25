"""CatalogUpdateView edits catalog metadata, visibility, groups and group
assignment only. It never adds or removes catalog items (ADR 0029 §9; items
are added and removed through catalog_item_add / catalog_item_remove)."""
from django.test import TestCase
from django.urls import reverse

from pipes.catalog.models import CatalogGroup, CatalogItem
from pipes.catalog.tests.factories import (
    make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)


class CatalogUpdateViewTest(TestCase):

    def setUp(self):
        make_roles()
        self.admin = make_user('admin')
        self.catalog = make_catalog('Cat', admin=self.admin)
        self.url = reverse('catalog_update', args=[self.catalog.pk])

    def item(self, name, catalog=None, group=None):
        return make_catalog_item(catalog or self.catalog, make_master(name), group=group)

    def post(self, data, **extra):
        self.client.force_login(self.admin)
        return self.client.post(self.url, {'name': self.catalog.name, **data}, **extra)

    # -- permissions and catalog metadata --------------------------------

    def test_login_required(self):
        self.assertEqual(self.client.post(self.url, {'name': 'X'}).status_code, 302)

    def test_non_admin_gets_403(self):
        self.client.force_login(make_user('viewer'))
        self.assertEqual(self.client.post(self.url, {'name': 'X'}).status_code, 403)

    def test_updates_name_and_description(self):
        self.post({'name': 'Updated', 'description': 'Desc'})
        self.catalog.refresh_from_db()
        self.assertEqual(self.catalog.name, 'Updated')
        self.assertEqual(self.catalog.description, 'Desc')

    def test_updates_is_public(self):
        self.post({'is_public': 'public'})
        self.catalog.refresh_from_db()
        self.assertTrue(self.catalog.is_public)

    def test_private_radio_value_sets_is_public_false(self):
        self.catalog.is_public = True
        self.catalog.save(update_fields=['is_public'])
        self.post({'is_public': 'private'})
        self.catalog.refresh_from_db()
        self.assertFalse(self.catalog.is_public)

    def test_stale_on_value_does_not_keep_catalog_public(self):
        """Only 'public' counts (ADR 0012 addendum). The template test pins that
        catalog-edit-form never sends the old checkbox value 'on'."""
        self.catalog.is_public = True
        self.catalog.save(update_fields=['is_public'])
        self.post({'is_public': 'on'})
        self.catalog.refresh_from_db()
        self.assertFalse(self.catalog.is_public)

    def test_group_assignment_with_is_public_public_keeps_catalog_public(self):
        self.catalog.is_public = True
        self.catalog.save(update_fields=['is_public'])
        group = make_group(self.catalog, 'G')
        item = self.item('m')
        self.post({'is_public': 'public', 'group_ids': [group.pk], 'group_names': ['G'],
                   f'group_{group.pk}_items': [item.pk]})
        self.catalog.refresh_from_db()
        self.assertTrue(self.catalog.is_public)

    def test_empty_name_returns_400(self):
        self.client.force_login(self.admin)
        response = self.client.post(self.url, {'name': '', 'description': 'Desc'})
        self.assertEqual(response.status_code, 400)
        self.catalog.refresh_from_db()
        self.assertEqual(self.catalog.name, 'Cat')

    def test_whitespace_only_name_returns_400(self):
        self.client.force_login(self.admin)
        response = self.client.post(self.url, {'name': '   '})
        self.assertEqual(response.status_code, 400)

    def test_redirects_to_detail_on_success(self):
        response = self.post({})
        self.assertRedirects(response, reverse('catalog_detail', args=[self.catalog.pk]),
                             fetch_redirect_response=False)

    def test_xhr_returns_json(self):
        response = self.post({}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.json(), {'ok': True})

    # -- groups ------------------------------------------------------------

    def test_creates_new_group(self):
        self.post({'new_group_names': ['NewGroup']})
        self.assertTrue(CatalogGroup.objects.filter(catalog=self.catalog, name='NewGroup').exists())

    def test_renames_existing_group(self):
        group = make_group(self.catalog, 'OldName', order=1)
        self.post({'group_ids': [group.pk], 'group_names': ['NewName']})
        group.refresh_from_db()
        self.assertEqual(group.name, 'NewName')

    def test_deletes_group_not_in_group_ids(self):
        group = make_group(self.catalog, 'ToDelete')
        self.post({})
        self.assertFalse(CatalogGroup.objects.filter(pk=group.pk).exists())

    def test_deleting_group_ungroups_its_items(self):
        group = make_group(self.catalog, 'G2')
        item = self.item('in-group', group=group)
        self.post({})
        self.assertFalse(CatalogGroup.objects.filter(pk=group.pk).exists())
        item.refresh_from_db()
        self.assertIsNone(item.group_id)
        self.assertEqual(item.catalog_id, self.catalog.pk)

    # -- group assignment ----------------------------------------------------

    def test_update_assigns_group_by_fk(self):
        group = make_group(self.catalog, 'G')
        to_group = self.item('to-group')
        to_ungrouped = self.item('to-ungrouped', group=group)
        to_new = self.item('to-new')
        self.post({
            'group_ids': [group.pk], 'group_names': ['G'],
            f'group_{group.pk}_items': [to_group.pk],
            'ungrouped_items': [to_ungrouped.pk],
            'new_group_names': ['Fresh'], 'new_group_0_items': [to_new.pk],
        })
        for item in (to_group, to_ungrouped, to_new):
            item.refresh_from_db()
        self.assertEqual(to_group.group_id, group.pk)
        self.assertIsNone(to_ungrouped.group_id)
        self.assertEqual(to_new.group, CatalogGroup.objects.get(catalog=self.catalog, name='Fresh'))

    def test_update_moves_item_from_group_a_to_group_b(self):
        group_a = make_group(self.catalog, 'A', order=1)
        group_b = make_group(self.catalog, 'B', order=2)
        item = self.item('mover', group=group_a)
        self.post({'group_ids': [group_a.pk, group_b.pk], 'group_names': ['A', 'B'],
                   f'group_{group_b.pk}_items': [item.pk]})
        item.refresh_from_db()
        self.assertEqual(item.group_id, group_b.pk)

    def test_update_moves_item_to_ungrouped(self):
        group = make_group(self.catalog, 'A')
        item = self.item('mover', group=group)
        self.post({'group_ids': [group.pk], 'group_names': ['A'],
                   'ungrouped_items': [item.pk]})
        item.refresh_from_db()
        self.assertIsNone(item.group_id)
        self.assertTrue(CatalogGroup.objects.filter(pk=group.pk).exists())

    def test_unlisted_item_keeps_its_group(self):
        group = make_group(self.catalog, 'G')
        item = self.item('unlisted', group=group)
        self.post({'group_ids': [group.pk], 'group_names': ['G']})
        item.refresh_from_db()
        self.assertEqual(item.group_id, group.pk)

    def test_update_ignores_item_pk_from_other_catalog(self):
        other = make_catalog('Other')
        other_group = make_group(other, 'OG')
        foreign = self.item('foreign', catalog=other, group=other_group)
        foreign_ungrouped = self.item('foreign-ungrouped', catalog=other)
        group = make_group(self.catalog, 'G')
        self.post({
            'group_ids': [group.pk], 'group_names': ['G'],
            f'group_{group.pk}_items': [foreign_ungrouped.pk],
            'ungrouped_items': [foreign.pk],
            'new_group_names': ['Fresh'], 'new_group_0_items': [foreign_ungrouped.pk],
        })
        foreign.refresh_from_db()
        foreign_ungrouped.refresh_from_db()
        self.assertEqual(foreign.group_id, other_group.pk)
        self.assertIsNone(foreign_ungrouped.group_id)
        self.assertEqual(foreign.catalog_id, other.pk)
        self.assertEqual(foreign_ungrouped.catalog_id, other.pk)

    def test_update_ignores_group_from_other_catalog(self):
        other = make_catalog('Other')
        foreign_group = make_group(other, 'Foreign')
        foreign_member = self.item('foreign-member', catalog=other, group=foreign_group)
        mine = self.item('mine')
        self.post({
            'group_ids': [foreign_group.pk], 'group_names': ['Hacked'],
            f'group_{foreign_group.pk}_items': [mine.pk],
        })
        foreign_group.refresh_from_db()
        self.assertEqual(foreign_group.name, 'Foreign')
        mine.refresh_from_db()
        self.assertIsNone(mine.group_id)
        foreign_member.refresh_from_db()
        self.assertEqual(foreign_member.group_id, foreign_group.pk)

    def test_update_does_not_add_or_remove_items(self):
        kept = self.item('kept')
        unlisted = self.item('unlisted')
        other = make_catalog('Other')
        foreign = self.item('foreign', catalog=other)
        loose_master = make_master('loose')
        before = set(CatalogItem.objects.filter(catalog=self.catalog).values_list('pk', flat=True))
        self.post({'ungrouped_items': [kept.pk, foreign.pk, 'abc', '999999'],
                   'new_group_names': ['N'], 'new_group_0_items': [loose_master.pk]})
        after = set(CatalogItem.objects.filter(catalog=self.catalog).values_list('pk', flat=True))
        self.assertEqual(before, after)
        self.assertEqual(after, {kept.pk, unlisted.pk})
        self.assertFalse(CatalogItem.objects.filter(entity=loose_master).exists())
        self.assertEqual(CatalogItem.objects.filter(catalog=other).count(), 1)
