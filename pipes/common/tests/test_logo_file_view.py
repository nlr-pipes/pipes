import shutil
import tempfile
from io import BytesIO

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse

from pipes.common.helpers.storage import AppServedS3Storage, logo_storage

NAME = 'catalogitem/1/' + 'a' * 32 + '.png'


class LogoFileViewTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        override = override_settings(MEDIA_ROOT=self.tmp)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def url(self, name):
        return reverse('logo_file', kwargs={'name': name})

    def store(self, name, data=b'IMG'):
        logo_storage().save(name, ContentFile(data))

    def test_serves_a_stored_logo_to_an_anonymous_visitor(self):
        self.store(NAME)
        resp = self.client.get(self.url(NAME))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(b''.join(resp.streaming_content), b'IMG')
        self.assertEqual(resp['Content-Type'], 'image/png')
        self.assertIn('immutable', resp['Cache-Control'])
        self.assertEqual(resp['X-Content-Type-Options'], 'nosniff')

    def test_svg_gets_a_sandbox_policy(self):
        name = 'catalog/3/' + 'b' * 32 + '.svg'
        self.store(name, b'<svg/>')
        resp = self.client.get(self.url(name))
        self.assertEqual(resp['Content-Type'], 'image/svg+xml')
        self.assertIn('sandbox', resp['Content-Security-Policy'])

    def test_missing_file_is_404(self):
        self.assertEqual(self.client.get(self.url(NAME)).status_code, 404)

    def test_names_outside_the_generated_pattern_are_404(self):
        for name in ('../secret.png', 'catalogitem/1/logo.png', 'other/1/' + 'a' * 32 + '.png',
                     'catalogitem/1/' + 'A' * 32 + '.png', 'catalogitem/1/' + 'a' * 32 + '.html',
                     'catalogitem/x/' + 'a' * 32 + '.png'):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(self.url(name)).status_code, 404)

    def test_post_is_not_allowed(self):
        self.assertEqual(self.client.post(self.url(NAME)).status_code, 405)


class AppServedS3StorageTests(TestCase):
    def test_url_is_the_app_address_not_an_s3_link(self):
        storage = AppServedS3Storage(bucket_name='bucket', location='catalog-logos')
        self.assertEqual(storage.url(NAME), f'/logos/{NAME}')
