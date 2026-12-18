from unittest.mock import patch

from django.core import mail
from django.test import TestCase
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
        recipients = sorted(m.to[0] for m in mail.outbox)
        # submitter + author contact (default metadata author) + curator
        self.assertEqual(recipients, ['a@example.com', 'submit_curator@example.com', 'submit_owner@example.com'])
        self.assertTrue(CatalogItem.objects.filter(catalog=self.catalog, entity=self.master).exists())

    def test_failed_submit_sends_nothing(self):
        self.client.post(self.url, {'catalog_id': self.catalog.pk})
        mail.outbox.clear()
        resp = self.client.post(self.url, {'catalog_id': self.catalog.pk})  # already in the catalog
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(mail.outbox, [])

    def test_email_failure_does_not_block_submission(self):
        with patch('pipes.notification.helpers.intake.submitted.send_mail', side_effect=RuntimeError('down')), \
                patch('pipes.notification.helpers.intake.curation_requested.send_mail', side_effect=RuntimeError('down')):
            with self.assertLogs('pipes.notification.helpers.shared.sender', level='ERROR'):
                resp = self.client.post(self.url, {'catalog_id': self.catalog.pk})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(CatalogItem.objects.filter(catalog=self.catalog, entity=self.master).exists())
