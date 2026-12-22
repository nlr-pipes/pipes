from unittest.mock import patch

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from pipes.catalog.models import CatalogItem
from pipes.catalog.tests.factories import bind, make_catalog, make_master, make_roles, make_user


class SubmitNotificationTests(TestCase):
    def setUp(self):
        from pipes.family.models import Family
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'})
        make_roles()
        self.owner = make_user('submit_owner')
        self.curator = make_user('submit_curator')
        self.master = make_master('sn_m1', owner=self.owner)
        self.catalog = make_catalog('Notify Cat')
        bind(self.owner, self.catalog, 'Viewer')
        bind(self.curator, self.catalog, 'Curator')
        self.url = reverse('mycatalog_model_master_submit', kwargs={'entity_pk': self.master.pk})
        self.client.force_login(self.owner)

    def test_submit_view_sends_both_emails_and_still_redirects(self):
        resp = self.client.post(self.url, {'catalog_id': self.catalog.pk})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(len(mail.outbox), 2)
        by_to = {tuple(m.to): m for m in mail.outbox}
        # email 1: to the submitter, the default metadata author (contact) is Cc'd
        submitted = by_to[('submit_owner@example.com',)]
        self.assertEqual(submitted.cc, ['a@example.com'])
        # email 2: one message to the curators
        self.assertEqual(by_to[('submit_curator@example.com',)].cc, [])
        self.assertTrue(CatalogItem.objects.filter(catalog=self.catalog, entity=self.master).exists())

    def test_failed_submit_sends_nothing(self):
        self.client.post(self.url, {'catalog_id': self.catalog.pk})
        mail.outbox.clear()
        resp = self.client.post(self.url, {'catalog_id': self.catalog.pk})  # already in the catalog
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(mail.outbox, [])

    def test_email_failure_does_not_block_submission(self):
        with patch('pipes.notification.helpers.plan.EmailMessage.send', side_effect=RuntimeError('down')):
            with self.assertLogs('pipes.notification.helpers.sender', level='ERROR'):
                resp = self.client.post(self.url, {'catalog_id': self.catalog.pk})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(CatalogItem.objects.filter(catalog=self.catalog, entity=self.master).exists())


class SubmitPreviewAndSelectionTests(SubmitNotificationTests):
    """Preview step and recipient selection (ADR 0044)."""

    def setUp(self):
        super().setUp()
        self.other = make_user('submit_other')
        bind(self.other, self.catalog, 'Curator')

    # The inherited tests assume a single curator; this class has its own.
    test_submit_view_sends_both_emails_and_still_redirects = None
    test_failed_submit_sends_nothing = None
    test_email_failure_does_not_block_submission = None

    def test_publish_modal_is_one_step_with_an_email_note(self):
        html = self.client.get(reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk})).content.decode()
        modal = html[html.index('id="submit-to-catalog-modal"'):]
        self.assertNotIn('data-email-preview', modal)
        self.assertNotIn('Review email', modal)
        self.assertIn('Submit for Publication to Catalog', modal)
        self.assertIn('you will receive a confirmation', modal)
        self.assertIn('curators will be notified to review the item and prepare it for publication.', modal)

    def test_preview_flag_is_no_longer_a_preview(self):
        resp = self.client.post(self.url, {'catalog_id': self.catalog.pk, 'preview': '1'})
        self.assertEqual(resp.status_code, 302)  # it submits like any other post

    @override_settings(PIPES_ENVIRONMENT='prod')
    def test_prod_ignores_selection_and_emails_everyone(self):
        self.client.post(self.url, {'catalog_id': self.catalog.pk})
        by_to = {tuple(m.to) for m in mail.outbox}
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn(('submit_owner@example.com',), by_to)
        self.assertEqual(sorted(mail.outbox[1].to if 'submit_owner@example.com' in mail.outbox[0].to
                                else mail.outbox[0].to),
                         ['submit_curator@example.com', 'submit_other@example.com'])

    def test_non_superuser_outside_prod_sends_no_email_but_still_submits(self):
        for env in ('local', 'dev', 'stage'):
            with self.subTest(env), override_settings(PIPES_ENVIRONMENT=env):
                CatalogItem.objects.filter(entity=self.master).delete()
                mail.outbox.clear()
                resp = self.client.post(self.url, {
                    'catalog_id': self.catalog.pk,
                    'recipients': ['submit_owner@example.com', 'a@example.com', 'submit_curator@example.com']})
                self.assertEqual(resp.status_code, 302)
                self.assertEqual(mail.outbox, [])
                self.assertTrue(CatalogItem.objects.filter(entity=self.master).exists())

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_true_mode_ticked_contact_and_one_curator(self):
        self.owner.is_superuser = True
        self.owner.save()
        self.client.post(self.url, {'catalog_id': self.catalog.pk,
                                    'recipients': ['submit_owner@example.com', 'a@example.com', 'submit_curator@example.com']})
        by_to = {tuple(m.to): m for m in mail.outbox}
        self.assertEqual(by_to[('submit_owner@example.com',)].cc, ['a@example.com'])
        self.assertEqual(by_to[('submit_curator@example.com',)].to, ['submit_curator@example.com'])
        self.assertEqual(len(mail.outbox), 2)

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_true_mode_address_not_in_plan_is_never_emailed(self):
        self.owner.is_superuser = True
        self.owner.save()
        self.client.post(self.url, {'catalog_id': self.catalog.pk, 'recipients': ['evil@example.com']})
        sent_to = [a for m in mail.outbox for a in m.to + m.cc]
        self.assertNotIn('evil@example.com', sent_to)

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_success_message_lists_who_was_emailed(self):
        self.owner.is_superuser = True
        self.owner.save()
        resp = self.client.post(self.url, {'catalog_id': self.catalog.pk,
                                           'recipients': ['submit_owner@example.com']}, follow=True)
        text = ' '.join(str(m) for m in resp.context['messages'])
        self.assertIn('Emailed: submit_owner@example.com', text)

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_non_superuser_success_message_says_no_email_was_sent(self):
        resp = self.client.post(self.url, {'catalog_id': self.catalog.pk}, follow=True)
        self.assertEqual(mail.outbox, [])
        self.assertIn('No email was sent', ' '.join(str(m) for m in resp.context['messages']))

    def _modal(self):
        html = self.client.get(reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk})).content.decode()
        return html[html.index('id="submit-to-catalog-modal"'):]

    def test_modal_hides_curator_section_from_a_non_superuser_in_every_environment(self):
        for env in ('local', 'dev', 'stage', 'prod'):
            with self.subTest(env), override_settings(PIPES_ENVIRONMENT=env):
                modal = self._modal()
                self.assertNotIn('Notification controls', modal)
                self.assertNotIn('submit_curator@example.com', self.client.get(
                    reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk})).content.decode())

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_modal_shows_curator_section_to_a_superuser(self):
        self.owner.is_superuser = True
        self.owner.save()
        modal = self._modal()
        self.assertIn('What this is for.', modal)
        self.assertNotIn('Control Curators', modal)
        page = self.client.get(reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk})).content.decode()
        self.assertIn('submit_curator@example.com', page)  # in the json_script the modal reads
        self.assertNotIn('checked disabled', modal)

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_superuser_nothing_ticked_sends_no_confirmation(self):
        self.owner.is_superuser = True
        self.owner.save()
        self.client.post(self.url, {'catalog_id': self.catalog.pk})
        self.assertEqual(mail.outbox, [])

    @override_settings(PIPES_ENVIRONMENT='dev')
    def test_modal_lists_confirmation_and_curation_checkboxes_unticked(self):
        self.owner.is_superuser = True
        self.owner.save()
        modal = self._modal()
        self.assertIn('Notification controls (Superuser only)', modal)
        self.assertIn('value="submit_owner@example.com"', modal)
        self.assertIn('value="a@example.com"', modal)
        self.assertIn('Asks the curators of the chosen catalog and group to review the item.', modal)
        self.assertNotIn('checked disabled', modal)

    @override_settings(PIPES_ENVIRONMENT='prod')
    def test_prod_modal_shows_the_section_with_every_box_ticked_and_locked(self):
        self.owner.is_superuser = True
        self.owner.save()
        modal = self._modal()
        self.assertEqual(modal.count('value="submit_owner@example.com" id="pc-sub-1" checked disabled'), 1)
        self.assertEqual(modal.count('value="a@example.com" id="pc-con-1" checked disabled'), 1)
        self.assertIn('All notifications are enabled in production', modal)
        # the curator boxes are ticked and locked too
        self.assertIn(':value="c.email"', modal)
        self.assertIn('checked disabled>', modal.split('x-for="c in curatorList"', 1)[1])

    @override_settings(PIPES_ENVIRONMENT='prod')
    def test_prod_superuser_cannot_withhold_anyone(self):
        self.owner.is_superuser = True
        self.owner.save()
        self.client.post(self.url, {'catalog_id': self.catalog.pk})  # nothing posted: disabled boxes post nothing
        sent_to = sorted(a for m in mail.outbox for a in m.to + m.cc)
        self.assertEqual(sent_to, ['a@example.com', 'submit_curator@example.com',
                                   'submit_other@example.com', 'submit_owner@example.com'])
