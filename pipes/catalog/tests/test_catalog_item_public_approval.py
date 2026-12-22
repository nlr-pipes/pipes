from django.test import SimpleTestCase, TestCase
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


from django.core import mail  # noqa: E402
from django.test import override_settings  # noqa: E402


class PublicApprovalPreviewAndSelectionTest(PublicApprovalActionTest):
    """Step 2 of Approve for Public Release and the recipient selection (ADR 0044)."""

    def setUp(self):
        super().setUp()
        self.wide = make_user('wide_pub')
        bind(self.wide, self.catalog, 'Curator')
        mail.outbox.clear()

    AGREE = {'agree_publication_disclaimer': '1', 'verified_org_license': '1'}

    def test_preview_returns_the_email_and_writes_nothing(self):
        resp = self.act('approve_public', preview='1', **self.AGREE)
        self.assertEqual(resp.status_code, 200)
        text = resp.content.decode()
        self.assertIn('curator_pub@example.com', text)
        self.assertIn('wide_pub@example.com', text)
        self.assertIn('approved for public', text)
        self.assertFalse(self.fresh().approved_public)
        self.assertEqual(mail.outbox, [])

    def test_preview_refused_without_both_boxes(self):
        resp = self.act('approve_public', preview='1', agree_publication_disclaimer='1')
        self.assertEqual(resp.status_code, 204)  # the real action then reports the missing box
        self.assertFalse(self.fresh().approved_public)

    def test_preview_refused_for_a_user_who_cannot_curate(self):
        self.client.force_login(make_user('nobody_pub'))
        resp = self.act('approve_public', preview='1', **self.AGREE)
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(self.fresh().approved_public)

    def test_preview_refused_when_not_published(self):
        item = self.fresh()
        item.status = S.UNCURATED
        item.save()
        self.assertEqual(self.act('approve_public', preview='1', **self.AGREE).status_code, 204)

    @override_settings(PIPES_ENVIRONMENT='prod')
    def test_prod_sends_to_everyone_whatever_is_posted(self):
        self.act('approve_public', recipients=['wide_pub@example.com'], **self.AGREE)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ['a@example.com'])  # the item's contact
        self.assertEqual(sorted(sent.cc), ['curator_pub@example.com', 'wide_pub@example.com'])

    @override_settings(PIPES_ENVIRONMENT='prod')
    def test_prod_emails_the_contacts_in_to_and_you_and_the_admins_in_cc(self):
        bind(make_user('boss_pub'), self.catalog, 'Admin')
        self.act('approve_public', **self.AGREE)
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ['a@example.com'])
        self.assertEqual(
            sorted(sent.cc), ['boss_pub@example.com', 'curator_pub@example.com', 'wide_pub@example.com'])

    @override_settings(PIPES_ENVIRONMENT='prod')
    def test_prod_preview_ticks_and_locks_every_box(self):
        import re
        bind(make_user('boss_pub'), self.catalog, 'Admin')
        text = self.act('approve_public', preview='1', **self.AGREE).content.decode()
        boxes = re.findall(r'<input[^>]*name="recipients"[^>]*>', text)
        self.assertGreaterEqual(len(boxes), 4)
        for box in boxes:
            self.assertIn('checked', box)
            self.assertIn('disabled', box)

    def test_preview_lists_the_contacts_under_to_and_the_rest_under_cc(self):
        text = self.act('approve_public', preview='1', **self.AGREE).content.decode()
        self.assertIn('data-section="to"', text)
        self.assertIn('data-section="cc"', text)
        self.assertLess(text.index('data-email="a@example.com"'), text.index('data-email="wide_pub@example.com"'))
        self.assertIn('<iframe', text)
        self.assertIn('Approve ', text)

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_non_superuser_outside_prod_approves_and_sends_nothing_even_if_ticked(self):
        self.act('approve_public', recipients=['curator_pub@example.com'], **self.AGREE)
        self.assertTrue(self.fresh().approved_public)
        self.assertEqual(mail.outbox, [])

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_true_mode_nothing_ticked_approves_and_sends_nothing(self):
        self.act('approve_public', **self.AGREE)
        self.assertTrue(self.fresh().approved_public)
        self.assertEqual(mail.outbox, [])

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_true_mode_only_ticked_and_in_plan_addresses_are_emailed(self):
        self.curator.is_superuser = True
        self.curator.save()
        self.act('approve_public', recipients=['curator_pub@example.com', 'evil@example.com'], **self.AGREE)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['curator_pub@example.com'])
        self.assertEqual(mail.outbox[0].cc, [])


class CuratePreviewTest(PublicApprovalActionTest):
    """Publish Curated Version has a step 2 only when the result is public (ADR 0044)."""

    def setUp(self):
        super().setUp()
        self.wide = make_user('wide_cur')
        bind(self.wide, self.catalog, 'Curator')
        self.master2 = make_master('cur_model', owner=self.admin)
        self.item2 = lifecycle.add_to_catalog(self.catalog, self.master2, self.admin)
        lifecycle.start_curation(self.item2, self.curator)
        self.item2 = CatalogItem.objects.get(pk=self.item2.pk)
        self.url2 = reverse('catalog_item_action', kwargs={'pk': self.item2.pk})
        mail.outbox.clear()

    def curate(self, item, **extra):
        meta = item.pending_metadata
        data = {'action': 'curate', 'expected_status': item.status, 'version_name': 'v1',
                'pending_fingerprint': item.pending_fingerprint,
                'pending_content_fingerprint': metadata_fingerprint(item.pending_metadata),
                'catalog_schema': meta.get('catalog_schema', 'default_catalog_model'),
                'name': meta.get('name', ''), 'type': meta.get('type', ''),
                'description': meta.get('description', '')}
        data.update(extra)
        return self.client.post(self.url2, data)

    def test_private_result_has_no_step_two(self):
        resp = self.curate(self.item2, preview='1')
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(CatalogItem.objects.get(pk=self.item2.pk).status, S.IN_CURATION)
        self.assertEqual(mail.outbox, [])

    def test_public_result_returns_the_email(self):
        item = CatalogItem.objects.get(pk=self.item2.pk)
        item.approved_public = True
        item.save()
        resp = self.curate(item, preview='1', agree_publication_disclaimer='1', verified_org_license='1')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('wide_cur@example.com', resp.content.decode())
        self.assertEqual(CatalogItem.objects.get(pk=self.item2.pk).status, S.IN_CURATION)

    def test_public_item_without_agreement_has_no_step_two(self):
        item = CatalogItem.objects.get(pk=self.item2.pk)
        item.approved_public = True
        item.save()
        self.assertEqual(self.curate(item, preview='1').status_code, 204)

    def test_preview_refused_for_a_non_curator(self):
        self.client.force_login(make_user('nobody_cur'))
        self.assertEqual(self.curate(self.item2, preview='1').status_code, 403)

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_true_mode_curating_a_public_item_sends_only_ticked(self):
        self.curator.is_superuser = True
        self.curator.save()
        item = CatalogItem.objects.get(pk=self.item2.pk)
        item.approved_public = True
        item.save()
        self.curate(item, recipients=['wide_cur@example.com'],
                    agree_publication_disclaimer='1', verified_org_license='1')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['wide_cur@example.com'])


class PublicApprovalPageWiringTest(PublicApprovalActionTest):
    def test_page_has_shared_preview_modal_and_approve_button_opens_it(self):
        html = self.client.get(self.detail).content.decode()
        self.assertIn('id="email-preview-modal"', html)
        self.assertIn('data-ep-action="approve_public"', html)
        self.assertNotIn('id="approve-public-modal"', html)
        self.assertIn('email-preview.js', html)


class PreviewScriptKeepsTheActionTest(SimpleTestCase):
    """The preview request disables the clicked button; a disabled submit button is left out of the
    POST, so the real submit lost `action` and the server answered "Unknown action" (the curate
    button's 204 path submits straight away). The script must enable the button before it submits."""

    def test_submit_as_enables_a_submit_button_before_requestSubmit(self):
        from pathlib import Path
        script = (Path(__file__).resolve().parents[2] / 'notification' / 'static' / 'js' / 'email-preview.js').read_text()
        body = script.split('function submitAs(form, button) {', 1)[1].split('\n  }\n', 1)[0]
        self.assertIn('button.disabled = false', body, 'the clicked button must be enabled before it submits')
        self.assertLess(body.index('button.disabled = false'), body.index('form.requestSubmit(button)'))
