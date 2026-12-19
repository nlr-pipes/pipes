from unittest.mock import patch

from django.core import mail
from django.test import RequestFactory, TestCase

from pipes.catalog.tests.factories import make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user
from pipes.notification.helpers.intake.submitted import send_submitted_emails


class SubmittedEmailTests(TestCase):
    def setUp(self):
        make_roles()
        self.submitter = make_user('sub')
        self.catalog = make_catalog('Grid Catalog')
        meta = {'name': 'Model One', 'authors': [{'email': 'a@example.com'}, {'email': 'b@example.com'}]}
        self.item = make_catalog_item(
            self.catalog, make_master('Model One', owner=self.submitter, metadata=meta))

    def _request(self, user=None):
        request = RequestFactory().get('/', HTTP_HOST='pipes.test')
        request.user = user or self.submitter
        return request

    def test_submitted_goes_to_submitter_and_contacts_one_message_each(self):
        sent = send_submitted_emails(self._request(), self.item)
        self.assertEqual(sent, 3)
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ['a@example.com', 'b@example.com', 'sub@example.com'])
        for message in mail.outbox:
            self.assertEqual(len(message.to), 1)
            self.assertEqual(message.bcc, [])
            self.assertEqual(message.cc, [])
        self.assertIn('Grid Catalog', mail.outbox[0].subject)
        self.assertIn('Model One', mail.outbox[0].subject)
        self.assertIn(f'/catalog/models/{self.item.pk}/', mail.outbox[0].body)
        self.assertIn('login', mail.outbox[0].body)

    def test_person_who_is_submitter_and_author_gets_one_email(self):
        self.submitter.email = 'A@example.com'
        self.submitter.save()
        sent = send_submitted_emails(self._request(), self.item)
        self.assertEqual(sent, 2)
        self.assertEqual(len([m for m in mail.outbox if m.to[0].lower() == 'a@example.com']), 1)

    def test_blank_submitter_email_still_notifies_contacts(self):
        self.submitter.email = ''
        self.submitter.save()
        self.assertEqual(send_submitted_emails(self._request(), self.item), 2)

    def test_mentions_pre_approval(self):
        self.assertIn('not requested', self._body())
        self.item.pre_approved_public = True
        self.item.save()
        self.assertIn('pre-approved', self._body())

    def test_names_the_group(self):
        self.item.group = make_group(self.catalog, 'Transmission')
        self.item.save()
        self.assertIn('Group: Transmission', self._body())

    def _body(self):
        mail.outbox.clear()
        send_submitted_emails(self._request(), self.item)
        return mail.outbox[0].body

    def test_send_failure_returns_fewer_and_never_raises(self):
        calls = {'n': 0}
        real = mail.send_mail

        def flaky(*args, **kwargs):
            calls['n'] += 1
            if calls['n'] == 1:
                raise RuntimeError('smtp down')
            return real(*args, **kwargs)

        with patch('pipes.notification.helpers.intake.submitted.send_mail', side_effect=flaky):
            with self.assertLogs('pipes.notification.helpers.shared.sender', level='ERROR'):
                sent = send_submitted_emails(self._request(), self.item)
        self.assertEqual(sent, 2)


class SubmittedEmailHardeningTests(TestCase):
    def setUp(self):
        make_roles()
        self.submitter = make_user('sub')
        self.submitter.first_name, self.submitter.last_name = 'Pat', "O'Brien"
        self.submitter.save()
        self.catalog = make_catalog("R&D's Catalog")
        self.item = make_catalog_item(self.catalog, make_master('M', owner=self.submitter, metadata={'name': 'Grid & "Storage"'}))

    def _request(self):
        request = RequestFactory().get('/', HTTP_HOST='pipes.test')
        request.user = self.submitter
        return request

    def test_plain_text_is_not_html_escaped(self):
        send_submitted_emails(self._request(), self.item)
        sent = mail.outbox[0]
        self.assertIn('R&D\'s Catalog', sent.subject)
        self.assertIn('Grid & "Storage"', sent.subject)
        self.assertIn("O'Brien", sent.body)
        self.assertNotIn('&amp;', sent.subject + sent.body)
        self.assertNotIn('&#x27;', sent.subject + sent.body)

    def test_rendering_failure_never_raises(self):
        with patch('pipes.notification.helpers.intake.submitted.render_to_string', side_effect=RuntimeError('tpl')):
            with self.assertLogs('pipes.notification.helpers.shared.sender', level='ERROR'):
                self.assertEqual(send_submitted_emails(self._request(), self.item), 0)
