from django.test import TestCase
from django.urls import reverse

from pipes.catalog.helpers import lifecycle
from pipes.catalog.helpers.fingerprint import metadata_fingerprint
from pipes.catalog.models import CatalogItem, CatalogItemStatus
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_master, make_roles, make_user,
)

S = CatalogItemStatus


class PublicApprovalActionTest(TestCase):
    """`approved_public` is a flag on the per-catalog CatalogItem, independent of
    its status. It can be set only on a Published item with the Publication
    Disclaimer agreed in the same POST, and it never outlives that status
    (ADR 0023, ADR 0029 §2)."""

    def setUp(self):
        from pipes.family.models import Family
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'})
        make_roles()
        self.admin = make_user('admin_pub')
        self.curator = make_user('curator_pub')
        self.catalog = make_catalog('Cat Pub', admin=self.admin)
        bind(self.curator, self.catalog, 'Curator')
        self.master = make_master('pub_model', owner=self.admin)
        self.item = make_catalog_item(self.catalog, self.master, status=S.PUBLISHED)
        self.url = reverse('catalog_item_action', kwargs={'pk': self.item.pk})
        self.detail = reverse('mycatalog_model_detail', kwargs={'pk': self.item.pk})
        self.client.force_login(self.curator)

    def act(self, action, **extra):
        item = CatalogItem.objects.get(pk=self.item.pk)
        data = {'action': action, 'expected_status': item.status,
                'pending_fingerprint': item.pending_fingerprint,
                'pending_content_fingerprint': metadata_fingerprint(item.pending_metadata),
                'version_name': 'v1'}
        data.update(extra)
        return self.client.post(self.url, data)

    def fresh(self):
        return CatalogItem.objects.get(pk=self.item.pk)

    def test_approve_with_disclaimer_succeeds(self):
        self.act('approve_public', agree_publication_disclaimer='1', verified_org_license='1')
        item = self.fresh()
        self.assertTrue(item.approved_public)
        self.assertEqual(item.published_by, self.curator)
        self.assertIsNotNone(item.published_at)

    def test_approve_without_disclaimer_is_rejected(self):
        resp = self.act('approve_public')
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(self.fresh().approved_public)

    def test_approve_on_in_curation_item_is_rejected(self):
        item = make_catalog_item(self.catalog, make_master('other', owner=self.admin),
                                 status=S.IN_CURATION)
        resp = self.client.post(reverse('catalog_item_action', kwargs={'pk': item.pk}), {
            'action': 'approve_public', 'expected_status': item.status,
            'pending_fingerprint': item.pending_fingerprint,
            'agree_publication_disclaimer': '1', 'verified_org_license': '1'})
        self.assertEqual(resp.status_code, 200)
        item.refresh_from_db()
        self.assertFalse(item.approved_public)

    def test_withdraw_clears_approved_public(self):
        self.act('approve_public', agree_publication_disclaimer='1', verified_org_license='1')
        self.act('withdraw')
        item = self.fresh()
        self.assertFalse(item.approved_public)
        self.assertIsNone(item.published_by)
        self.assertIsNone(item.published_at)

    def test_reapproving_after_clear_succeeds(self):
        self.act('approve_public', agree_publication_disclaimer='1', verified_org_license='1')
        self.act('clear_public')
        self.assertFalse(self.fresh().approved_public)
        self.act('approve_public', agree_publication_disclaimer='1', verified_org_license='1')
        self.assertTrue(self.fresh().approved_public)

    def test_new_version_without_agreement_clears_public(self):
        self.act('approve_public', agree_publication_disclaimer='1', verified_org_license='1')
        version = self.master.current_version
        version.metadata = dict(version.metadata, description='v2')
        version.save()
        item = lifecycle.pull_in(self.fresh(), self.curator)
        lifecycle.start_curation(item, self.curator)
        item = self.fresh()
        self.act('curate', name='pub_model', catalog_schema='default_catalog_model', type='Capacity Expansion', description='v2')
        item = self.fresh()
        self.assertEqual(item.status, S.PUBLISHED)
        self.assertFalse(item.approved_public)

    def test_approve_redirects_to_item_page_with_success_message(self):
        self.client.force_login(self.curator)
        item = self.fresh()
        resp = self.client.post(self.url, {
            'action': 'approve_public', 'expected_status': item.status,
            'pending_fingerprint': item.pending_fingerprint,
            'agree_publication_disclaimer': '1', 'verified_org_license': '1'}, follow=True)
        self.assertRedirects(resp, self.detail)
        self.assertTrue(any('approved for public' in str(m).lower()
                            for m in resp.context['messages']))
