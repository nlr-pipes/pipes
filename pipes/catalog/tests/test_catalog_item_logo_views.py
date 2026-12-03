"""Views download item logos before the row lock; upload and reload actions (ADR 0040 §4-§5).

The network seam `pipes.catalog.helpers.logo._http_get` is always patched; no test
touches the real network."""
import io
import os
import socket
import tempfile
from unittest.mock import patch

from django.contrib.messages import get_messages
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from PIL import Image

from pipes.catalog.helpers.fingerprint import metadata_fingerprint
from pipes.catalog.helpers.lifecycle import START_FIRST_MESSAGE
from pipes.catalog.helpers.logo import MAX_LOGO_BYTES, LogoError
from pipes.catalog.models import CatalogItem, CatalogItemStatus
from pipes.catalog.tests.factories import (
    bind, default_metadata, make_catalog, make_catalog_item, make_master, make_roles, make_user,
)

S = CatalogItemStatus
LOGO_URL = 'https://example.com/logo.png'
NEW_URL = 'https://example.com/new-logo.png'
HTTP_GET = 'pipes.catalog.helpers.logo._http_get'


def png_bytes(colour='red'):
    buf = io.BytesIO()
    Image.new('RGB', (4, 4), colour).save(buf, 'PNG')
    return buf.getvalue()


def logo_metadata(name='m1', url=LOGO_URL):
    meta = default_metadata(name)
    meta['logo_url'] = url
    return meta


class LogoViewMixin:
    def set_up_logo_fixtures(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        override = override_settings(MEDIA_ROOT=self.tmp.name)
        override.enable()
        self.addCleanup(override.disable)
        from pipes.family.models import Family
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'})
        make_roles()
        self.admin = make_user('admin')
        self.curator = make_user('curator')
        self.stranger = make_user('stranger')
        self.catalog = make_catalog('Cat', admin=self.admin)
        bind(self.curator, self.catalog, 'Curator')
        self.master = make_master('m1', owner=self.admin, metadata=logo_metadata())

    # ---- helpers ----

    def exists(self, name):
        return bool(name) and os.path.exists(os.path.join(self.tmp.name, name))

    def reload(self, item):
        return CatalogItem.objects.get(pk=item.pk)

    def in_curation(self, **kw):
        return make_catalog_item(self.catalog, self.master, status=S.IN_CURATION, **kw)

    def action(self, item, action, user=None, **extra):
        self.client.force_login(user or self.curator)
        data = {'action': action, 'expected_status': item.status,
                'pending_fingerprint': item.pending_fingerprint,
                'pending_content_fingerprint': metadata_fingerprint(item.pending_metadata)}
        data.update(extra)
        return self.client.post(reverse('catalog_item_action', kwargs={'pk': item.pk}), data)

    def form(self, item, **overrides):
        meta = item.pending_metadata or {}
        data = {'name': meta.get('name', 'm1'), 'catalog_schema': 'default_catalog_model',
                'type': meta.get('type', 'Capacity Expansion'),
                'description': meta.get('description', 'desc'),
                'logo_url': meta.get('logo_url') or ''}
        data.update(overrides)
        return data

    def messages_of(self, resp):
        return [(m.level_tag, m.message) for m in get_messages(resp.wsgi_request)]


class LogoViewBase(LogoViewMixin, TestCase):
    def setUp(self):
        self.set_up_logo_fixtures()

    def post_on_commit(self, *args, **kwargs):
        with self.captureOnCommitCallbacks(execute=True):
            return self.action(*args, **kwargs)


class AddAndSubmitTests(LogoViewBase):
    def test_add_view_downloads_master_logo_into_pending_logo(self):
        self.client.force_login(self.admin)
        with patch(HTTP_GET, return_value=png_bytes()) as get:
            self.client.post(reverse('catalog_item_add', kwargs={'pk': self.catalog.pk}),
                             {'entity_ids': [self.master.pk]})
        get.assert_called_once_with(LOGO_URL)
        item = CatalogItem.objects.get(catalog=self.catalog, entity=self.master)
        self.assertTrue(item.pending_logo)
        self.assertTrue(self.exists(item.pending_logo.name))
        self.assertFalse(item.logo)

    def test_add_view_private_host_url_still_adds_item_with_warning(self):
        self.client.force_login(self.admin)
        infos = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('10.0.0.5', 443))]
        with patch('socket.getaddrinfo', return_value=infos):
            resp = self.client.post(reverse('catalog_item_add', kwargs={'pk': self.catalog.pk}),
                                    {'entity_ids': [self.master.pk]})
        item = CatalogItem.objects.get(catalog=self.catalog, entity=self.master)
        self.assertFalse(item.pending_logo)
        reason = 'The logo address is not a public address.'
        self.assertIn(f'Logo could not be loaded: {reason}', item.note)
        self.assertIn(('warning', f'Logo could not be loaded: {reason}'), self.messages_of(resp))
        self.assertIn(('success', 'Added 1 item to Cat.'), self.messages_of(resp))

    def test_submit_to_catalog_downloads_logo(self):
        self.client.force_login(self.admin)
        with patch(HTTP_GET, return_value=png_bytes()) as get:
            self.client.post(
                reverse('mycatalog_model_master_submit', kwargs={'entity_pk': self.master.pk}),
                {'catalog_id': self.catalog.pk})
        get.assert_called_once_with(LOGO_URL)
        item = CatalogItem.objects.get(catalog=self.catalog, entity=self.master)
        self.assertTrue(item.pending_logo)
        self.assertTrue(self.exists(item.pending_logo.name))

    def test_submit_to_catalog_download_failure_warns(self):
        self.client.force_login(self.admin)
        with patch(HTTP_GET, side_effect=LogoError('boom')):
            resp = self.client.post(
                reverse('mycatalog_model_master_submit', kwargs={'entity_pk': self.master.pk}),
                {'catalog_id': self.catalog.pk})
        item = CatalogItem.objects.get(catalog=self.catalog, entity=self.master)
        self.assertFalse(item.pending_logo)
        self.assertIn(('warning', 'Logo could not be loaded: boom'), self.messages_of(resp))


class PullInTests(LogoViewBase):
    def test_pull_in_downloads_new_master_url(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED)
        version = self.master.current_version
        version.metadata = logo_metadata(url=NEW_URL)
        version.save()
        with patch(HTTP_GET, return_value=png_bytes()) as get:
            resp = self.post_on_commit(item, 'pull_in')
        self.assertEqual(resp.status_code, 302)
        get.assert_called_once_with(NEW_URL)
        item = self.reload(item)
        self.assertEqual(item.pending_metadata['logo_url'], NEW_URL)
        self.assertTrue(item.pending_logo)
        self.assertTrue(self.exists(item.pending_logo.name))

    def test_pull_in_with_no_master_logo_clears_stale_pending_logo(self):
        item = self.in_curation()
        item.pending_logo.save('logo.png', ContentFile(png_bytes()), save=True)
        old = item.pending_logo.name
        version = self.master.current_version
        version.metadata = default_metadata('m1')
        version.save()
        with patch(HTTP_GET) as get:
            resp = self.post_on_commit(item, 'pull_in')
        self.assertEqual(resp.status_code, 302)
        get.assert_not_called()
        item = self.reload(item)
        self.assertFalse(item.pending_logo)
        self.assertFalse(self.exists(old))


class SaveTests(LogoViewBase):
    def test_save_with_changed_logo_url_downloads(self):
        item = self.in_curation()
        with patch(HTTP_GET, return_value=png_bytes()) as get:
            resp = self.post_on_commit(item, 'save', **self.form(item, logo_url=NEW_URL))
        self.assertEqual(resp.status_code, 302)
        get.assert_called_once_with(NEW_URL)
        item = self.reload(item)
        self.assertEqual(item.pending_metadata['logo_url'], NEW_URL)
        self.assertTrue(item.pending_logo)
        self.assertTrue(self.exists(item.pending_logo.name))

    def test_save_with_same_url_does_not_download(self):
        item = self.in_curation()
        with patch(HTTP_GET, return_value=png_bytes()) as get:
            resp = self.post_on_commit(item, 'save', **self.form(item, description='changed'))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(get.call_count, 0)
        self.assertEqual(self.reload(item).pending_metadata['description'], 'changed')

    def test_save_with_blank_logo_field_validates_and_clears_pending_logo(self):
        item = self.in_curation()
        item.pending_logo.save('logo.png', ContentFile(png_bytes()), save=True)
        old = item.pending_logo.name
        with patch(HTTP_GET) as get:
            resp = self.post_on_commit(item, 'save', **self.form(item, logo_url=''))
        self.assertEqual(resp.status_code, 302)
        get.assert_not_called()
        item = self.reload(item)
        self.assertFalse((item.pending_metadata.get('logo_url') or '').strip())
        self.assertFalse(item.pending_logo)
        self.assertFalse(self.exists(old))

    def test_save_download_failure_saves_and_warns(self):
        item = self.in_curation()
        with patch(HTTP_GET, side_effect=LogoError('boom')):
            resp = self.post_on_commit(item, 'save', **self.form(item, logo_url=NEW_URL))
        self.assertEqual(resp.status_code, 302)
        item = self.reload(item)
        self.assertEqual(item.pending_metadata['logo_url'], NEW_URL)
        self.assertFalse(item.pending_logo)
        self.assertIn('Logo could not be loaded: boom', item.note)
        msgs = self.messages_of(resp)
        self.assertIn(('success', 'Your changes were saved.'), msgs)
        self.assertIn(('warning', 'Logo could not be loaded: boom'), msgs)

    def test_save_on_curation_required_item_does_not_download(self):
        item = make_catalog_item(self.catalog, self.master)
        with patch(HTTP_GET, return_value=png_bytes()) as get:
            resp = self.post_on_commit(item, 'save', **self.form(item, logo_url=NEW_URL))
        self.assertEqual(resp.status_code, 200)
        get.assert_not_called()
        self.assertContains(resp, START_FIRST_MESSAGE)

    def test_curate_after_logo_change_moves_logo_to_live(self):
        item = self.in_curation()
        with patch(HTTP_GET, return_value=png_bytes()):
            resp = self.post_on_commit(item, 'curate', **self.form(item, logo_url=NEW_URL))
        self.assertEqual(resp.status_code, 302)
        item = self.reload(item)
        self.assertEqual(item.status, S.VERSION_CURATED)
        self.assertEqual(item.live_metadata['logo_url'], NEW_URL)
        self.assertTrue(item.logo)
        self.assertTrue(self.exists(item.logo.name))
        self.assertFalse(item.pending_logo)


class UploadTests(LogoViewBase):
    def upload(self, item, content, name='logo.png', user=None):
        return self.post_on_commit(
            item, 'upload_logo', user=user,
            logo_file=SimpleUploadedFile(name, content, content_type='image/png'))

    def test_upload_logo_stores_file_and_writes_metadata_url(self):
        item = self.in_curation()
        with patch(HTTP_GET) as get:
            resp = self.upload(item, png_bytes())
        self.assertEqual(resp.status_code, 302)
        get.assert_not_called()
        item = self.reload(item)
        self.assertTrue(item.pending_logo)
        self.assertTrue(self.exists(item.pending_logo.name))
        self.assertEqual(item.pending_metadata['logo_url'],
                         f'http://testserver{item.pending_logo.url}')
        self.assertIn('Logo uploaded', item.note)
        self.assertIn(('success', 'The logo was saved.'), self.messages_of(resp))

    def test_upload_rejects_non_image(self):
        item = self.in_curation()
        resp = self.upload(item, b'not an image at all', name='logo.txt')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'The logo is not a valid image.')
        item = self.reload(item)
        self.assertFalse(item.pending_logo)
        self.assertEqual(item.pending_metadata['logo_url'], LOGO_URL)

    def test_upload_rejects_over_size(self):
        item = self.in_curation()
        resp = self.upload(item, b'\0' * (MAX_LOGO_BYTES + 1))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'The logo file is larger than 2 MB.')
        self.assertFalse(self.reload(item).pending_logo)

    def test_upload_without_file_is_refused(self):
        item = self.in_curation()
        resp = self.post_on_commit(item, 'upload_logo')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Choose an image file to upload.')

    def test_upload_requires_curator_and_in_curation(self):
        item = self.in_curation()
        resp = self.upload(item, png_bytes(), user=self.stranger)
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(self.reload(item).pending_logo)

        required = make_catalog_item(
            self.catalog, make_master('m2', owner=self.admin, metadata=logo_metadata('m2')))
        resp = self.upload(required, png_bytes())
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, START_FIRST_MESSAGE)
        self.assertFalse(self.reload(required).pending_logo)

    def test_upload_with_stale_content_fingerprint_is_refused(self):
        item = self.in_curation()
        resp = self.post_on_commit(
            item, 'upload_logo', pending_content_fingerprint='stale',
            logo_file=SimpleUploadedFile('logo.png', png_bytes(), content_type='image/png'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'This item changed since you opened it.')
        self.assertFalse(self.reload(item).pending_logo)


class ReloadTests(LogoViewBase):
    def test_reload_logo_retries_failed_download(self):
        item = self.in_curation()
        with patch(HTTP_GET, return_value=png_bytes()) as get:
            resp = self.post_on_commit(item, 'reload_logo')
        self.assertEqual(resp.status_code, 302)
        get.assert_called_once_with(LOGO_URL)
        item = self.reload(item)
        self.assertTrue(item.pending_logo)
        self.assertTrue(self.exists(item.pending_logo.name))
        self.assertIn('Logo reloaded', item.note)
        self.assertIn(('success', 'The logo was reloaded.'), self.messages_of(resp))

    def test_reload_logo_failure_warns(self):
        item = self.in_curation()
        with patch(HTTP_GET, side_effect=LogoError('boom')):
            resp = self.post_on_commit(item, 'reload_logo')
        self.assertEqual(resp.status_code, 302)
        item = self.reload(item)
        self.assertFalse(item.pending_logo)
        self.assertIn('Logo could not be loaded: boom', item.note)
        self.assertIn(('warning', 'Logo could not be loaded: boom'), self.messages_of(resp))

    def test_reload_logo_needs_in_curation_and_does_not_download_otherwise(self):
        item = make_catalog_item(self.catalog, self.master)
        with patch(HTTP_GET) as get:
            resp = self.post_on_commit(item, 'reload_logo')
        self.assertEqual(resp.status_code, 200)
        get.assert_not_called()
        self.assertContains(resp, START_FIRST_MESSAGE)

    def test_reload_logo_with_stale_content_fingerprint_is_refused(self):
        item = self.in_curation()
        with patch(HTTP_GET, return_value=png_bytes()):
            resp = self.post_on_commit(item, 'reload_logo', pending_content_fingerprint='stale')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'This item changed since you opened it.')
        self.assertFalse(self.reload(item).pending_logo)


class RowLockTests(LogoViewMixin, TransactionTestCase):
    """Django's TestCase wraps every test in a transaction, so `in_atomic_block` is only
    meaningful under TransactionTestCase."""

    def setUp(self):
        self.set_up_logo_fixtures()

    def test_download_is_not_called_inside_the_row_lock(self):
        calls = []

        def fake_get(url):
            calls.append(url)
            assert connection.in_atomic_block is False, 'download ran inside a transaction'
            return png_bytes()

        item = self.in_curation()
        with patch(HTTP_GET, side_effect=fake_get):
            resp = self.action(item, 'save', **self.form(item, logo_url=NEW_URL))
            self.assertEqual(resp.status_code, 302)
            item = self.reload(item)
            resp = self.action(item, 'reload_logo')
            self.assertEqual(resp.status_code, 302)
            item.status = S.VERSION_CURATED
            item.live_metadata, item.live_fingerprint = item.pending_metadata, item.pending_fingerprint
            item.pending_metadata, item.pending_fingerprint = None, ''
            item.save()
            resp = self.action(item, 'pull_in')
            self.assertEqual(resp.status_code, 302)
        self.assertEqual(calls, [NEW_URL, NEW_URL, LOGO_URL])
        self.assertTrue(self.reload(item).pending_logo)
