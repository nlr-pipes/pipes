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

    def _preview(self, **extra):
        return self.client.post(self.url, {'catalog_id': self.catalog.pk, 'preview': '1', **extra})

    def test_preview_shows_email_and_writes_nothing(self):
        resp = self._preview()
        self.assertEqual(resp.status_code, 200)
        text = resp.content.decode()
        self.assertIn('submit_owner@example.com', text)
        self.assertIn('a@example.com', text)
        self.assertIn('submit_curator@example.com', text)
        self.assertIn('submit_other@example.com', text)
        self.assertIn('Notify Cat', text)
        self.assertFalse(CatalogItem.objects.filter(entity=self.master).exists())
        self.assertEqual(mail.outbox, [])

    def test_preview_refused_without_edit_permission(self):
        self.client.force_login(self.curator)
        resp = self._preview()
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(CatalogItem.objects.filter(entity=self.master).exists())

    def test_preview_refuses_what_the_action_refuses(self):
        self.client.post(self.url, {'catalog_id': self.catalog.pk})  # already in the catalog now
        resp = self._preview()
        self.assertEqual(resp.status_code, 400)
        self.assertIn('already in the catalog', resp.content.decode())

    def test_preview_of_a_pre_approval_without_the_boxes_is_400_not_a_redirect(self):
        self.catalog.is_public = True
        self.catalog.save()
        resp = self._preview(pre_approve_public='1')
        self.assertEqual(resp.status_code, 400)

    def test_preview_of_unknown_group_is_404(self):
        self.assertEqual(self._preview(group_id='99999').status_code, 404)

    def test_preview_posts_through_csrf(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        page = client.get(reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))
        token = page.cookies['csrftoken'].value
        resp = client.post(self.url, {'catalog_id': self.catalog.pk, 'preview': '1',
                                      'csrfmiddlewaretoken': token})
        self.assertEqual(resp.status_code, 200)

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=False)
    def test_false_mode_ignores_selection_and_emails_everyone(self):
        self.client.post(self.url, {'catalog_id': self.catalog.pk})
        by_to = {tuple(m.to) for m in mail.outbox}
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn(('submit_owner@example.com',), by_to)
        self.assertEqual(sorted(mail.outbox[1].to if 'submit_owner@example.com' in mail.outbox[0].to
                                else mail.outbox[0].to),
                         ['submit_curator@example.com', 'submit_other@example.com'])

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_true_mode_nothing_ticked_sends_only_the_submitter_confirmation(self):
        resp = self.client.post(self.url, {'catalog_id': self.catalog.pk})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['submit_owner@example.com'])
        self.assertEqual(mail.outbox[0].cc, [])
        self.assertTrue(CatalogItem.objects.filter(entity=self.master).exists())

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_true_mode_ticked_contact_and_one_curator(self):
        self.client.post(self.url, {'catalog_id': self.catalog.pk,
                                    'recipients': ['a@example.com', 'submit_curator@example.com']})
        by_to = {tuple(m.to): m for m in mail.outbox}
        self.assertEqual(by_to[('submit_owner@example.com',)].cc, ['a@example.com'])
        self.assertEqual(by_to[('submit_curator@example.com',)].to, ['submit_curator@example.com'])
        self.assertEqual(len(mail.outbox), 2)

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_true_mode_address_not_in_plan_is_never_emailed(self):
        self.client.post(self.url, {'catalog_id': self.catalog.pk, 'recipients': ['evil@example.com']})
        sent_to = [a for m in mail.outbox for a in m.to + m.cc]
        self.assertNotIn('evil@example.com', sent_to)

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_success_message_lists_who_was_emailed(self):
        resp = self.client.post(self.url, {'catalog_id': self.catalog.pk}, follow=True)
        text = ' '.join(str(m) for m in resp.context['messages'])
        self.assertIn('Emailed: submit_owner@example.com', text)

    @override_settings(PIPES_NOTIFICATION_CONTROLLED=True)
    def test_true_mode_with_no_submitter_email_and_nothing_ticked_says_no_email(self):
        self.owner.email = ''
        self.owner.save()
        resp = self.client.post(self.url, {'catalog_id': self.catalog.pk}, follow=True)
        self.assertEqual(mail.outbox, [])
        self.assertIn('No email was sent', ' '.join(str(m) for m in resp.context['messages']))
