from django.test import TestCase
from django.urls import reverse

from pipes.catalog.helpers import lifecycle
from pipes.catalog.helpers.fingerprint import metadata_fingerprint
from pipes.catalog.models import CatalogItem, CatalogItemStatus
from pipes.catalog.tests.factories import bind, make_catalog, make_master, make_roles, make_user

S = CatalogItemStatus


class PreApprovalCurationActionTests(TestCase):
    def setUp(self):
        from pipes.family.models import Family
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'})
        make_roles()
        self.owner = make_user('owner_pa')
        self.curator = make_user('curator_pa')
        self.catalog = make_catalog('Cat PA', admin=self.owner)
        bind(self.curator, self.catalog, 'Curator')
        # Includes `catalog_schema` (required, no schema default) up front, matching
        # what the pending-copy form always resubmits (see `post()` below) — so a
        # curate POST that resubmits every identity field unchanged really is a
        # no-op, as a real submission of this form would be.
        metadata = {
            'catalog_schema': 'default_catalog_model', 'name': 'm_pa',
            'type': 'Capacity Expansion', 'description': 'desc',
            'requirements': {}, 'other': {},
            'authors': [{'first_name': 'A', 'last_name': 'Author', 'email': 'a@example.com',
                         'organization': 'NLR'}],
        }
        self.master = make_master('m_pa', owner=self.owner, metadata=metadata)
        self.item = lifecycle.add_to_catalog(self.catalog, self.master, self.owner, pre_approve_public=True)
        lifecycle.start_curation(self.item, self.curator)
        self.item.refresh_from_db()
        self.url = reverse('catalog_item_action', kwargs={'pk': self.item.pk})
        self.client.force_login(self.curator)

    def post(self, **extra):
        item = CatalogItem.objects.get(pk=self.item.pk)
        meta = item.pending_metadata or {}
        data = {'action': 'curate', 'expected_status': item.status, 'version_name': 'v1',
                'pending_fingerprint': item.pending_fingerprint,
                'pending_content_fingerprint': metadata_fingerprint(item.pending_metadata),
                # Identity fields a real submission always carries (ADR 0029 §9's
                # pending-copy form); without them the FORM_ACTIONS metadata
                # rebuild (CatalogItemActionView._apply) fails schema validation
                # on the required `catalog_schema` field before curate() runs —
                # unrelated to what this test is checking. See other curate
                # tests' `form()` helper in test_catalog_item_action_view.py.
                'catalog_schema': 'default_catalog_model',
                'name': meta.get('name', 'm_pa'),
                'type': meta.get('type', 'Capacity Expansion'),
                'description': meta.get('description', 'desc')}
        data.update(extra)
        return self.client.post(self.url, data)

    def test_curate_unchanged_pre_approved_item_publishes_without_any_checkbox(self):
        self.post()
        item = CatalogItem.objects.get(pk=self.item.pk)
        self.assertTrue(item.approved_public)
        self.assertEqual(item.published_by, self.owner)

    def test_auto_applied_pre_approval_at_curation_notifies_contacts(self):
        from django.core import mail
        self.post()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('curator_pa@example.com', mail.outbox[0].cc)  # the approver (the acting curator), Cc'd
        self.assertIn('a@example.com', mail.outbox[0].to)  # the item's author contact

    def test_publish_curated_version_uses_the_approval_recipients(self):
        """Same rule as Approve for Public Release: To the contacts, Cc you, the submitter, the admins and curators."""
        from django.core import mail
        bind(make_user('boss_pa'), self.catalog, 'Admin')
        self.post()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['a@example.com'])
        self.assertEqual(sorted(mail.outbox[0].cc), ['boss_pa@example.com', 'curator_pa@example.com', 'owner_pa@example.com'])

    def test_curate_changed_item_with_both_boxes_publishes(self):
        item = CatalogItem.objects.get(pk=self.item.pk)
        item.pending_metadata = {**item.pending_metadata, 'description': 'edited'}
        item.save()
        self.post(confirm_pending_changes='1', agree_publication_disclaimer='1', verified_org_license='1')
        item.refresh_from_db()
        self.assertTrue(item.approved_public)
        self.assertEqual(item.published_by, self.curator)

    def test_curate_changed_item_with_one_box_does_not_publish(self):
        item = CatalogItem.objects.get(pk=self.item.pk)
        item.pending_metadata = {**item.pending_metadata, 'description': 'edited'}
        item.save()
        self.post(confirm_pending_changes='1')
        item.refresh_from_db()
        self.assertFalse(item.approved_public)

    def test_item_detail_context_flags_unchanged_pre_approval(self):
        resp = self.client.get(reverse('mycatalog_model_detail', kwargs={'pk': self.item.pk}))
        self.assertTrue(resp.context['pre_approval_unchanged'])

    def test_item_detail_context_flags_changed_pre_approval(self):
        item = CatalogItem.objects.get(pk=self.item.pk)
        item.pending_metadata = {**item.pending_metadata, 'description': 'edited'}
        item.save()
        resp = self.client.get(reverse('mycatalog_model_detail', kwargs={'pk': self.item.pk}))
        self.assertFalse(resp.context['pre_approval_unchanged'])

    def test_pending_form_shows_auto_publish_note_when_unchanged(self):
        resp = self.client.get(reverse('mycatalog_model_detail', kwargs={'pk': self.item.pk}))
        self.assertContains(resp, 'become Approved Public automatically')
        self.assertNotContains(resp, 'name="confirm_pending_changes"')

    def test_pending_form_shows_confirmation_checkboxes_when_changed(self):
        item = CatalogItem.objects.get(pk=self.item.pk)
        item.pending_metadata = {**item.pending_metadata, 'description': 'edited'}
        item.save()
        resp = self.client.get(reverse('mycatalog_model_detail', kwargs={'pk': self.item.pk}))
        self.assertContains(resp, 'name="confirm_pending_changes"')
        self.assertContains(resp, 'name="agree_publication_disclaimer"')
