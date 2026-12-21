from django.test import TestCase
from django.urls import reverse

from pipes.catalog.models import CatalogItem
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)


def submit_url(entity, kind='model'):
    return reverse(f'mycatalog_{kind}_master_submit', kwargs={'entity_pk': entity.pk})


class SubmitToCatalogTests(TestCase):
    def setUp(self):
        from pipes.family.models import Family
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'})
        make_roles()
        self.owner = make_user('submit_owner')
        self.viewer = make_user('submit_viewer')
        self.master = make_master('submit_m1', owner=self.owner)
        self.public_catalog = make_catalog('Public Cat', is_public=True)
        self.private_catalog = make_catalog('Private Cat')
        bind(self.owner, self.private_catalog, 'Viewer')
        bind(self.owner, self.public_catalog, 'Viewer')

    def test_editor_submits_to_public_catalog_creates_uncurated_item(self):
        self.client.force_login(self.owner)
        resp = self.client.post(submit_url(self.master), {'catalog_id': self.public_catalog.pk})
        item = CatalogItem.objects.get(catalog=self.public_catalog, entity=self.master)
        self.assertEqual(item.status, 'uncurated')
        self.assertFalse(item.pre_approved_public)
        self.assertRedirects(resp, reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))

    def test_editor_submits_to_private_catalog_with_only_viewer_access(self):
        self.client.force_login(self.owner)
        resp = self.client.post(submit_url(self.master), {'catalog_id': self.private_catalog.pk})
        self.assertTrue(CatalogItem.objects.filter(catalog=self.private_catalog, entity=self.master).exists())

    def test_pre_approve_without_the_verification_box_is_refused(self):
        self.client.force_login(self.owner)
        self.client.post(submit_url(self.master),
                         {'catalog_id': self.public_catalog.pk, 'pre_approve_public': '1',
                          'agree_publication_disclaimer': '1'})
        self.assertFalse(CatalogItem.objects.filter(catalog=self.public_catalog, entity=self.master).exists())

    def test_submit_with_pre_approve_sets_pre_approved_fields(self):
        self.client.force_login(self.owner)
        self.client.post(submit_url(self.master),
                         {'catalog_id': self.public_catalog.pk, 'pre_approve_public': '1',
                          'agree_publication_disclaimer': '1', 'verified_org_license': '1'})
        item = CatalogItem.objects.get(catalog=self.public_catalog, entity=self.master)
        self.assertTrue(item.pre_approved_public)
        self.assertEqual(item.pre_approved_by, self.owner)

    def test_non_editor_forbidden(self):
        viewer_only = make_user('viewer_only')
        bind(viewer_only, self.master, 'Viewer')
        self.client.force_login(viewer_only)
        resp = self.client.post(submit_url(self.master), {'catalog_id': self.public_catalog.pk})
        self.assertEqual(resp.status_code, 403)

    def test_catalog_user_cannot_see_404s_and_creates_nothing(self):
        self.client.force_login(self.owner)
        resp = self.client.post(submit_url(self.master), {'catalog_id': self.private_catalog.pk + 999})
        self.assertEqual(resp.status_code, 404)
        self.assertFalse(CatalogItem.objects.filter(entity=self.master).exists())

    def test_malformed_catalog_id_404s_and_creates_nothing(self):
        self.client.force_login(self.owner)
        resp = self.client.post(submit_url(self.master), {'catalog_id': 'not-a-number'})
        self.assertEqual(resp.status_code, 404)
        self.assertFalse(CatalogItem.objects.filter(entity=self.master).exists())

    def test_submit_to_catalog_already_holding_entity_shows_error(self):
        make_catalog_item(self.public_catalog, self.master)
        self.client.force_login(self.owner)
        resp = self.client.post(submit_url(self.master), {'catalog_id': self.public_catalog.pk})
        self.assertRedirects(resp, reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))
        self.assertEqual(CatalogItem.objects.filter(catalog=self.public_catalog, entity=self.master).count(), 1)

    def test_submit_with_group_in_chosen_catalog_sets_it(self):
        group = make_group(self.public_catalog, 'Group A')
        self.client.force_login(self.owner)
        self.client.post(submit_url(self.master),
                         {'catalog_id': self.public_catalog.pk, 'group_id': group.pk})
        item = CatalogItem.objects.get(catalog=self.public_catalog, entity=self.master)
        self.assertEqual(item.group, group)

    def test_submit_without_group_leaves_it_ungrouped(self):
        make_group(self.public_catalog, 'Group A')
        self.client.force_login(self.owner)
        self.client.post(submit_url(self.master), {'catalog_id': self.public_catalog.pk})
        item = CatalogItem.objects.get(catalog=self.public_catalog, entity=self.master)
        self.assertIsNone(item.group)

    def test_submit_with_group_from_a_different_catalog_404s_and_creates_nothing(self):
        other_catalog = make_catalog('Other Cat', is_public=True)
        group = make_group(other_catalog, 'Group A')
        self.client.force_login(self.owner)
        resp = self.client.post(submit_url(self.master),
                                {'catalog_id': self.public_catalog.pk, 'group_id': group.pk})
        self.assertEqual(resp.status_code, 404)
        self.assertFalse(CatalogItem.objects.filter(entity=self.master).exists())

    def test_submit_with_malformed_group_id_404s_and_creates_nothing(self):
        self.client.force_login(self.owner)
        resp = self.client.post(submit_url(self.master),
                                {'catalog_id': self.public_catalog.pk, 'group_id': 'not-a-number'})
        self.assertEqual(resp.status_code, 404)
        self.assertFalse(CatalogItem.objects.filter(entity=self.master).exists())

    def test_master_page_context_has_groups_per_eligible_catalog(self):
        group = make_group(self.public_catalog, 'Group A')
        self.client.force_login(self.owner)
        resp = self.client.get(reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))
        catalog_groups = resp.context['catalog_groups']
        self.assertEqual(catalog_groups[str(self.public_catalog.pk)], [{'pk': group.pk, 'name': 'Group A'}])
        self.assertEqual(catalog_groups[str(self.private_catalog.pk)], [])

    def test_retired_master_forbidden(self):
        self.master.is_active = False
        self.master.save()
        self.client.force_login(self.owner)
        resp = self.client.post(submit_url(self.master), {'catalog_id': self.public_catalog.pk})
        self.assertEqual(resp.status_code, 403)

    def test_master_page_offers_catalogs_not_already_holding_the_entity(self):
        already_in = make_catalog('Already In', is_public=True)
        make_catalog_item(already_in, self.master)
        self.client.force_login(self.owner)
        resp = self.client.get(reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))
        names = [c.name for c in resp.context['eligible_catalogs']]
        self.assertIn('Public Cat', names)
        self.assertNotIn('Already In', names)
        self.assertEqual(resp.context['submit_url'], submit_url(self.master))

    def test_master_page_hides_submit_for_non_editor(self):
        viewer_only = make_user('viewer_only2')
        bind(viewer_only, self.master, 'Viewer')
        bind(viewer_only, self.public_catalog, 'Viewer')
        self.client.force_login(viewer_only)
        resp = self.client.get(reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))
        self.assertIsNone(resp.context['submit_url'])
        self.assertFalse(resp.context['eligible_catalogs'])

    def test_master_page_renders_submit_modal_with_eligible_catalog_option(self):
        self.client.force_login(self.owner)
        resp = self.client.get(reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))
        self.assertContains(resp, 'Publish to Catalog')
        self.assertContains(resp, 'Public Cat')

    def test_master_page_hides_submit_for_retired_master(self):
        self.master.is_active = False
        self.master.save()
        self.client.force_login(self.owner)
        resp = self.client.get(reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))
        self.assertIsNone(resp.context['submit_url'])
        self.assertFalse(resp.context['eligible_catalogs'])
        self.assertNotContains(resp, 'Publish to Catalog')

    def test_public_catalog_without_a_role_is_refused_and_not_offered(self):
        unbound = make_catalog('Unbound Public', is_public=True)
        self.client.force_login(self.owner)
        resp = self.client.post(submit_url(self.master), {'catalog_id': unbound.pk})
        self.assertEqual(resp.status_code, 404)
        self.assertFalse(CatalogItem.objects.filter(catalog=unbound).exists())
        page = self.client.get(reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))
        self.assertNotIn('Unbound Public', [c.name for c in page.context['eligible_catalogs']])
        self.assertNotContains(page, 'Unbound Public')

    def test_pre_approval_is_ignored_for_a_private_catalog(self):
        self.client.force_login(self.owner)
        self.client.post(submit_url(self.master),
                         {'catalog_id': self.private_catalog.pk, 'pre_approve_public': '1',
                          'agree_publication_disclaimer': '1', 'verified_org_license': '1'})
        item = CatalogItem.objects.get(catalog=self.private_catalog, entity=self.master)
        self.assertFalse(item.pre_approved_public)

    def test_pre_approve_radio_zero_does_not_pre_approve(self):
        self.client.force_login(self.owner)
        self.client.post(submit_url(self.master),
                         {'catalog_id': self.public_catalog.pk, 'pre_approve_public': '0'})
        item = CatalogItem.objects.get(catalog=self.public_catalog, entity=self.master)
        self.assertFalse(item.pre_approved_public)

    def test_superuser_is_offered_every_catalog(self):
        admin = make_user('submit_super')
        admin.is_superuser = True
        admin.save()
        other = make_catalog('Other Private')
        self.client.force_login(admin)
        page = self.client.get(reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))
        names = [c.name for c in page.context['eligible_catalogs']]
        self.assertIn('Other Private', names)

    def test_pre_approve_without_agreement_is_refused_and_creates_nothing(self):
        self.client.force_login(self.owner)
        resp = self.client.post(submit_url(self.master),
                                {'catalog_id': self.public_catalog.pk, 'pre_approve_public': '1'})
        self.assertRedirects(resp, reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))
        self.assertFalse(CatalogItem.objects.filter(entity=self.master).exists())
