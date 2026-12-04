"""CatalogLogoView: catalog and group logo upload, URL, remove (ADR 0040 §5)."""
import io
import tempfile
from unittest import mock

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from pipes.catalog.helpers import logo
from pipes.catalog.helpers.logo import logo_storage
from pipes.catalog.tests.factories import bind, make_catalog, make_group, make_roles, make_user


def png_bytes(colour='red', size=(4, 4)):
    buf = io.BytesIO()
    Image.new('RGB', size, colour).save(buf, 'PNG')
    return buf.getvalue()


def upload(data=None, name='logo.png'):
    return SimpleUploadedFile(name, data if data is not None else png_bytes(), 'image/png')


class CatalogLogoViewTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        override = override_settings(MEDIA_ROOT=tmp.name)
        override.enable()
        self.addCleanup(override.disable)
        make_roles()
        self.admin = make_user('admin')
        self.catalog = make_catalog('Cat', admin=self.admin)
        self.group = make_group(self.catalog, 'G1')
        self.url = reverse('catalog_logo', args=[self.catalog.pk])
        self.detail = reverse('catalog_detail', args=[self.catalog.pk])

    def post(self, data, user=None):
        self.client.force_login(user or self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(self.url, data)

    def set_existing(self, obj, colour='blue'):
        obj.logo.save('old.png', ContentFile(png_bytes(colour)), save=True)
        return obj.logo.name

    def test_admin_uploads_catalog_logo(self):
        resp = self.post({'target': 'catalog', 'logo_file': upload()})
        self.assertRedirects(resp, self.detail, fetch_redirect_response=False)
        self.catalog.refresh_from_db()
        self.assertTrue(self.catalog.logo)
        self.assertTrue(logo_storage().exists(self.catalog.logo.name))
        self.assertEqual(self.catalog.updated_by, self.admin)

    def test_admin_sets_group_logo_from_url(self):
        with mock.patch.object(logo, '_http_get', return_value=png_bytes()) as get:
            self.post({'target': f'group:{self.group.pk}', 'logo_url': ' https://example.com/l.png '})
        get.assert_called_once_with('https://example.com/l.png')
        self.group.refresh_from_db()
        self.assertTrue(self.group.logo)
        self.catalog.refresh_from_db()
        self.assertFalse(self.catalog.logo)

    def test_remove_clears_and_deletes_file(self):
        name = self.set_existing(self.catalog)
        self.post({'target': 'catalog', 'remove': '1'})
        self.catalog.refresh_from_db()
        self.assertFalse(self.catalog.logo)
        self.assertFalse(logo_storage().exists(name))

    def test_remove_wins_over_upload(self):
        name = self.set_existing(self.group)
        self.post({'target': f'group:{self.group.pk}', 'remove': '1', 'logo_file': upload()})
        self.group.refresh_from_db()
        self.assertFalse(self.group.logo)
        self.assertFalse(logo_storage().exists(name))

    def test_replace_deletes_old_file(self):
        old = self.set_existing(self.catalog)
        self.post({'target': 'catalog', 'logo_file': upload(png_bytes('green'))})
        self.catalog.refresh_from_db()
        self.assertNotEqual(self.catalog.logo.name, old)
        self.assertFalse(logo_storage().exists(old))
        self.assertTrue(logo_storage().exists(self.catalog.logo.name))

    def test_upload_wins_over_url(self):
        with mock.patch.object(logo, '_http_get') as get:
            self.post({'target': 'catalog', 'logo_file': upload(), 'logo_url': 'https://example.com/l.png'})
        get.assert_not_called()
        self.catalog.refresh_from_db()
        self.assertTrue(self.catalog.logo)

    def test_non_admin_forbidden(self):
        for role in ('Curator', 'Viewer'):
            user = make_user(f'u-{role}')
            bind(user, self.catalog, role)
            with mock.patch.object(logo, '_http_get') as get:
                resp = self.post({'target': 'catalog', 'logo_url': 'https://example.com/l.png'}, user)
            self.assertEqual(resp.status_code, 403, role)
            get.assert_not_called()
        self.catalog.refresh_from_db()
        self.assertFalse(self.catalog.logo)

    def test_group_of_other_catalog_404(self):
        other = make_group(make_catalog('Other', admin=self.admin), 'OG')
        resp = self.post({'target': f'group:{other.pk}', 'logo_file': upload()})
        self.assertEqual(resp.status_code, 404)
        other.refresh_from_db()
        self.assertFalse(other.logo)

    def test_malformed_target_404(self):
        for target in ('', 'bogus', 'group:', 'group:abc', 'group:99999'):
            self.assertEqual(self.post({'target': target, 'logo_file': upload()}).status_code, 404, target)

    def test_bad_image_rejected_nothing_changed(self):
        old = self.set_existing(self.catalog)
        resp = self.post({'target': 'catalog', 'logo_file': upload(b'not an image')}, None)
        self.assertRedirects(resp, self.detail, fetch_redirect_response=False)
        self.assertTrue([m for m in resp.wsgi_request._messages if m.level_tag == 'error'])
        self.catalog.refresh_from_db()
        self.assertEqual(self.catalog.logo.name, old)
        self.assertTrue(logo_storage().exists(old))

    def test_oversize_upload_rejected(self):
        resp = self.post({'target': 'catalog', 'logo_file': upload(b'x' * (logo.MAX_LOGO_BYTES + 1))})
        self.assertTrue([m for m in resp.wsgi_request._messages if m.level_tag == 'error'])
        self.catalog.refresh_from_db()
        self.assertFalse(self.catalog.logo)

    def test_certificate_error_url_is_an_error_that_suggests_uploading_a_file(self):
        import ssl
        old = self.set_existing(self.catalog)
        with mock.patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', ('8.8.8.8', 443))]), \
                mock.patch('http.client.HTTPSConnection.connect',
                           side_effect=ssl.SSLCertVerificationError(1, 'certificate verify failed')):
            resp = self.post({'target': 'catalog', 'logo_url': 'https://inl.example/logo.png'})
        errors = [m.message for m in resp.wsgi_request._messages if m.level_tag == 'error']
        self.assertEqual(errors, ["The logo site's security certificate could not be verified. "
                                  "Download the image and use Upload file instead."])
        self.catalog.refresh_from_db()
        self.assertEqual(self.catalog.logo.name, old)

    def test_private_host_url_rejected(self):
        old = self.set_existing(self.catalog)
        with mock.patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', ('10.0.0.5', 80))]), \
                mock.patch('http.client.HTTPConnection.connect') as connect:
            resp = self.post({'target': 'catalog', 'logo_url': 'http://internal.example/l.png'})
        connect.assert_not_called()
        self.assertTrue([m for m in resp.wsgi_request._messages if m.level_tag == 'error'])
        self.catalog.refresh_from_db()
        self.assertEqual(self.catalog.logo.name, old)

    def test_nothing_supplied_is_an_error(self):
        resp = self.post({'target': 'catalog'})
        self.assertTrue([m for m in resp.wsgi_request._messages if m.level_tag == 'error'])

    def test_anonymous_redirected_to_login(self):
        resp = self.client.post(self.url, {'target': 'catalog', 'logo_file': upload()})
        self.assertEqual(resp.status_code, 302)
        self.assertIn('login', resp['Location'])
