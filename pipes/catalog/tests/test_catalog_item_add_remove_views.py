from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse

from pipes.catalog.helpers import lifecycle
from pipes.catalog.models import CatalogItem, CatalogItemStatus
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)

S = CatalogItemStatus


class AddRemoveBase(TestCase):
    def setUp(self):
        from pipes.family.models import Family
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'})
        make_roles()
        self.admin = make_user('admin')
        self.curator = make_user('curator')
        self.owner = make_user('owner')
        self.catalog = make_catalog('Cat', admin=self.admin)
        bind(self.curator, self.catalog, 'Curator')
        self.master = make_master('m1', owner=self.admin)

    def add_url(self, catalog=None):
        return reverse('catalog_item_add', kwargs={'pk': (catalog or self.catalog).pk})

    def remove_url(self, item, catalog=None):
        return reverse('catalog_item_remove',
                       kwargs={'pk': (catalog or item.catalog).pk, 'item_pk': item.pk})

    def restore_url(self, item, catalog=None):
        return reverse('catalog_item_restore',
                       kwargs={'pk': (catalog or item.catalog).pk, 'item_pk': item.pk})

    def curated(self, entity=None):
        item = make_catalog_item(self.catalog, entity or self.master)
        item = lifecycle.start_curation(item, self.curator)
        return lifecycle.curate(item, self.curator)


class AddTests(AddRemoveBase):
    def test_admin_adds_visible_master_creates_curation_required_item(self):
        self.client.force_login(self.admin)
        r = self.client.post(self.add_url(), {'entity_ids': [self.master.pk]})
        self.assertRedirects(r, reverse('catalog_detail', kwargs={'pk': self.catalog.pk}),
                             fetch_redirect_response=False)
        item = CatalogItem.objects.get(catalog=self.catalog, entity=self.master)
        self.assertEqual(item.status, S.CURATION_REQUIRED)

    def test_non_admin_add_forbidden(self):
        self.client.force_login(self.owner)
        r = self.client.post(self.add_url(), {'entity_ids': [self.master.pk]})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(CatalogItem.objects.filter(catalog=self.catalog).exists())

    def test_curator_add_forbidden(self):
        self.client.force_login(self.curator)
        r = self.client.post(self.add_url(), {'entity_ids': [self.master.pk]})
        self.assertEqual(r.status_code, 403)

    def test_add_entity_admin_cannot_see_is_404_and_writes_nothing(self):
        hidden = make_master('hidden', owner=self.owner)
        self.client.force_login(self.admin)
        r = self.client.post(self.add_url(), {'entity_ids': [self.master.pk, hidden.pk]})
        self.assertEqual(r.status_code, 404)
        self.assertFalse(CatalogItem.objects.filter(catalog=self.catalog).exists())

    def test_add_retired_master_rejected(self):
        self.master.is_active = False
        self.master.save()
        self.client.force_login(self.admin)
        self.client.post(self.add_url(), {'entity_ids': [self.master.pk]})
        self.assertFalse(CatalogItem.objects.filter(catalog=self.catalog).exists())

    def test_add_group_from_other_catalog_404(self):
        other = make_catalog('Other', admin=self.admin)
        foreign = make_group(other, 'G')
        self.client.force_login(self.admin)
        r = self.client.post(self.add_url(),
                             {'entity_ids': [self.master.pk], 'group_id': foreign.pk})
        self.assertEqual(r.status_code, 404)
        self.assertFalse(CatalogItem.objects.filter(catalog=self.catalog).exists())

    def test_add_into_own_group(self):
        group = make_group(self.catalog, 'G')
        self.client.force_login(self.admin)
        self.client.post(self.add_url(), {'entity_ids': [self.master.pk], 'group_id': group.pk})
        self.assertEqual(CatalogItem.objects.get(catalog=self.catalog).group, group)

    def test_add_requires_login(self):
        r = self.client.post(self.add_url(), {'entity_ids': [self.master.pk]})
        self.assertEqual(r.status_code, 302)

    def test_add_non_ascii_digit_ids_404_and_write_nothing(self):
        # '²' passes str.isdigit() but int() rejects it; it must 404, not 500.
        make_group(self.catalog, 'G')
        self.client.force_login(self.admin)
        r = self.client.post(self.add_url(), {'entity_ids': ['\u00b2']})
        self.assertEqual(r.status_code, 404)
        r = self.client.post(self.add_url(),
                             {'entity_ids': [self.master.pk], 'group_id': '\u00b2'})
        self.assertEqual(r.status_code, 404)
        self.assertFalse(CatalogItem.objects.filter(catalog=self.catalog).exists())

    def test_add_non_catalog_kind_404(self):
        other = make_master('proj', kind='project', owner=self.admin)
        self.client.force_login(self.admin)
        r = self.client.post(self.add_url(), {'entity_ids': [other.pk]})
        self.assertEqual(r.status_code, 404)


class RemoveTests(AddRemoveBase):
    def test_simple_delete_allowed_for_never_curated(self):
        item = make_catalog_item(self.catalog, self.master)
        self.client.force_login(self.admin)
        r = self.client.post(self.remove_url(item), {'mode': 'delete'})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(CatalogItem.objects.filter(pk=item.pk).exists())

    def test_simple_delete_refused_for_previously_curated(self):
        item = self.curated()
        self.client.force_login(self.admin)
        r = self.client.post(self.remove_url(item), {'mode': 'delete'}, follow=True)
        self.assertTrue(CatalogItem.objects.filter(pk=item.pk).exists())
        self.assertContains(r, 'Choose Archive or Delete permanently.')

    def test_archive_hides_item_from_live_items(self):
        from pipes.catalog.helpers.visibility import status_visible_items
        item = self.curated()
        self.client.force_login(self.admin)
        self.client.post(self.remove_url(item), {'mode': 'archive'})
        item.refresh_from_db()
        self.assertTrue(item.archived)
        self.assertFalse(status_visible_items(self.admin, 'catalog_model')
                         .filter(pk=item.pk).exists())

    def test_restore_brings_back_exact_state(self):
        item = self.curated()
        before = (item.status, item.live_metadata, item.live_fingerprint, item.curated_by_id,
                  item.curated_at, item.approved_public)
        self.client.force_login(self.admin)
        self.client.post(self.remove_url(item), {'mode': 'archive'})
        self.client.post(self.restore_url(item))
        item.refresh_from_db()
        self.assertFalse(item.archived)
        self.assertEqual(before, (item.status, item.live_metadata, item.live_fingerprint,
                                  item.curated_by_id, item.curated_at, item.approved_public))

    def test_permanent_delete_requires_typed_name(self):
        item = self.curated()
        self.client.force_login(self.admin)
        r = self.client.post(self.remove_url(item),
                             {'mode': 'delete_permanently', 'confirm_name': 'nope'}, follow=True)
        self.assertTrue(CatalogItem.objects.filter(pk=item.pk).exists())
        self.assertContains(r, "Type the item&#x27;s name exactly to delete it permanently.")
        self.client.post(self.remove_url(item),
                         {'mode': 'delete_permanently', 'confirm_name': self.master.name})
        self.assertFalse(CatalogItem.objects.filter(pk=item.pk).exists())

    def test_remove_item_from_other_catalog_404(self):
        other = make_catalog('Other', admin=self.admin)
        item = self.curated()
        self.client.force_login(self.admin)
        r = self.client.post(self.remove_url(item, catalog=other), {'mode': 'archive'})
        self.assertEqual(r.status_code, 404)
        item.refresh_from_db()
        self.assertFalse(item.archived)
        r = self.client.post(self.restore_url(item, catalog=other))
        self.assertEqual(r.status_code, 404)

    def test_curator_remove_forbidden(self):
        item = self.curated()
        self.client.force_login(self.curator)
        r = self.client.post(self.remove_url(item), {'mode': 'archive'})
        self.assertEqual(r.status_code, 403)

    def test_unknown_mode_leaves_item(self):
        item = self.curated()
        self.client.force_login(self.admin)
        self.client.post(self.remove_url(item), {'mode': 'bogus'})
        self.assertTrue(CatalogItem.objects.filter(pk=item.pk).exists())


class ModalRenderTests(AddRemoveBase):
    def test_modal_renders_stakes_and_default_archive(self):
        item = self.curated()
        item.approved_public = True
        item.save()
        html = render_to_string('partials/catalog-item-remove-modal.html',
                                {'item': item})
        self.assertIn('value="archive"', html)
        self.assertIn('confirm_name', html)
        self.assertIn('Ask a curator to clear Approved Public', html)
        self.assertNotIn('Withdraw public approval', html)

    def test_item_page_shows_remove_action_to_admin_only(self):
        item = self.curated()
        url = reverse('mycatalog_model_detail', kwargs={'pk': item.pk})
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(url), 'Remove from catalog')
        self.client.force_login(self.curator)
        self.assertNotContains(self.client.get(url), 'Remove from catalog')
