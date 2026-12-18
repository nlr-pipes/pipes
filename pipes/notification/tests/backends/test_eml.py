import contextlib
import email
import io
import tempfile
from email import policy
from pathlib import Path

from django.core.mail import EmailMessage, get_connection
from django.test import SimpleTestCase, override_settings

BACKEND = 'pipes.notification.helpers.backends.eml.EmlFileEmailBackend'
LOGGER = 'pipes.notification.helpers.backends.eml'


class EmlFileEmailBackendTests(SimpleTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / 'nested' / 'emails'  # created on demand
        settings_override = override_settings(EMAIL_BACKEND=BACKEND, EMAIL_FILE_PATH=str(self.dir))
        settings_override.enable()
        self.addCleanup(settings_override.disable)

    def _send(self, subject='Hello', body='Plain body', to=('a@x.org',), html=False, **kw):
        message = EmailMessage(subject, body, 'PIPES <pipes@x.org>', list(to), **kw)
        if html:
            message.content_subtype = 'html'
        return message.send()

    def _files(self):
        return sorted(self.dir.glob('*.eml'))

    def test_saves_one_eml_file_per_message_and_creates_the_directory(self):
        self.assertEqual(self._send(), 1)
        self._send(subject='Second')
        self.assertEqual(len(self._files()), 2)

    def test_file_is_a_parseable_message_with_headers_and_body(self):
        self._send(subject='Curation reminder: Cat', body='Body text', to=('a@x.org', 'b@x.org'))
        with open(self._files()[0], 'rb') as fh:
            parsed = email.message_from_binary_file(fh, policy=policy.default)
        self.assertEqual(parsed['Subject'], 'Curation reminder: Cat')
        self.assertEqual(parsed['To'], 'a@x.org, b@x.org')
        self.assertIn('pipes@x.org', parsed['From'])
        self.assertIsNotNone(parsed['Date'])
        self.assertIn('Body text', parsed.get_body().get_content())

    def test_html_message_keeps_its_content_type(self):
        self._send(body='<p>Hi</p>', html=True)
        with open(self._files()[0], 'rb') as fh:
            parsed = email.message_from_binary_file(fh, policy=policy.default)
        self.assertEqual(parsed.get_content_type(), 'text/html')

    def test_unsafe_subject_cannot_escape_the_directory(self):
        self._send(subject='../../etc/passwd: a/b\\c *?')
        files = self._files()
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].parent, self.dir)

    def test_logs_path_subject_and_recipients_but_not_the_body(self):
        with self.assertLogs(LOGGER, level='INFO') as logs:
            self._send(subject='Hello', body='SECRET-BODY-TEXT')
        line = logs.output[0]
        self.assertIn('Hello', line)
        self.assertIn('a@x.org', line)
        self.assertIn('.eml', line)
        self.assertNotIn('SECRET-BODY-TEXT', line)

    def test_prints_nothing_to_stdout(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self._send(body='SECRET-BODY-TEXT')
        self.assertEqual(out.getvalue(), '')

    def test_send_messages_with_no_messages_returns_zero(self):
        self.assertEqual(get_connection().send_messages([]), 0)
        self.assertFalse(self.dir.exists())
