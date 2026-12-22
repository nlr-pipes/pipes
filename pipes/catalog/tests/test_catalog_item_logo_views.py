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
from pipes.catalog.helpers import lifecycle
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
                'logo_url': meta.get('logo_url') or '', 'version_name': 'v1'}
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
        self.assertTrue(any(tag == 'success' and text.startswith('Added 1 item to Cat.')
                            for tag, text in self.messages_of(resp)))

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
        item = make_catalog_item(self.catalog, self.master, status=S.PUBLISHED)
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

    def test_save_on_uncurated_item_does_not_download(self):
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
        self.assertEqual(item.status, S.PUBLISHED)
        self.assertEqual(item.live_metadata['logo_url'], NEW_URL)
        self.assertTrue(item.logo)
        self.assertTrue(self.exists(item.logo.name))
        self.assertFalse(item.pending_logo)


class ItemLogoViewTests(LogoViewBase):
    """`catalog_item_logo`: a direct logo edit at any status, outside the curation form."""

    def post_logo(self, item, user=None, file_bytes=None, **data):
        self.client.force_login(user or self.curator)
        if file_bytes is not None:
            data['logo_file'] = SimpleUploadedFile('logo.png', file_bytes, content_type='image/png')
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse('catalog_item_logo', kwargs={'pk': item.pk}), data)

    def required(self):
        return make_catalog_item(self.catalog, self.master)

    def test_upload_file_at_uncurated_stores_logo_without_touching_status_or_metadata(self):
        item = self.required()
        before = (item.status, item.pending_metadata, item.pending_fingerprint)
        resp = self.post_logo(item, file_bytes=png_bytes())
        self.assertEqual(resp.status_code, 302)
        item = self.reload(item)
        self.assertTrue(item.pending_logo)
        self.assertTrue(item.logo)
        self.assertTrue(self.exists(item.logo.name))
        self.assertEqual((item.status, item.pending_metadata, item.pending_fingerprint), before)
        self.assertIn('Logo set', item.note)
        self.assertIn(('success', 'The logo was saved.'), self.messages_of(resp))

    def test_storage_failure_is_logged_with_its_traceback_and_answers_500(self):
        item = self.required()
        self.client.raise_request_exception = False
        with patch('pipes.catalog.views.CatalogItemLogoView.lifecycle.set_logo',
                   side_effect=OSError('bucket not writable')):
            with self.assertLogs('pipes.catalog.views.CatalogItemLogoView', 'ERROR') as logs:
                resp = self.post_logo(item, file_bytes=png_bytes())
        self.assertEqual(resp.status_code, 500)
        self.assertIn(f'catalog item {item.pk} failed', logs.output[0])
        self.assertIn('bucket not writable', logs.output[0])

    def test_url_is_downloaded_and_stored(self):
        item = self.in_curation()
        with patch(HTTP_GET, return_value=png_bytes()) as get:
            resp = self.post_logo(item, logo_url=NEW_URL)
        self.assertEqual(resp.status_code, 302)
        get.assert_called_once_with(NEW_URL)
        self.assertTrue(self.reload(item).logo)

    def test_failed_url_keeps_current_logo_and_shows_error(self):
        item = self.in_curation()
        self.post_logo(item, file_bytes=png_bytes('red'))
        before = self.reload(item).logo.name
        with patch(HTTP_GET, side_effect=LogoError('The logo could not be downloaded.')):
            resp = self.post_logo(item, logo_url=NEW_URL)
        self.assertIn(
            ('error', 'The logo could not be downloaded. Download the image and use Upload file instead.'),
            self.messages_of(resp))
        self.assertEqual(self.reload(item).logo.name, before)

    def test_rejects_non_image_and_over_size_and_empty_form(self):
        item = self.in_curation()
        for kwargs, text in (
            ({'file_bytes': b'not an image at all'}, 'The logo is not a valid image.'),
            ({'file_bytes': b'\0' * (MAX_LOGO_BYTES + 1)}, 'The logo file is larger than 2 MB.'),
            ({}, 'Choose an image file or enter a logo URL.'),
        ):
            resp = self.post_logo(item, **kwargs)
            self.assertIn(('error', text), self.messages_of(resp))
        self.assertFalse(self.reload(item).logo)

    def test_replacing_deletes_the_old_file(self):
        item = self.in_curation()
        self.post_logo(item, file_bytes=png_bytes('red'))
        old = self.reload(item).logo.name
        self.post_logo(item, file_bytes=png_bytes('green'))
        new = self.reload(item).logo.name
        self.assertNotEqual(old, new)
        self.assertFalse(self.exists(old))
        self.assertTrue(self.exists(new))

    def test_remove_clears_both_slots_and_files(self):
        item = self.in_curation()
        self.post_logo(item, file_bytes=png_bytes())
        names = [self.reload(item).logo.name, self.reload(item).pending_logo.name]
        resp = self.post_logo(item, remove='1')
        item = self.reload(item)
        self.assertFalse(item.logo)
        self.assertFalse(item.pending_logo)
        for name in names:
            self.assertFalse(self.exists(name))
        self.assertIn('Logo removed', item.note)
        self.assertIn(('success', 'The logo was removed.'), self.messages_of(resp))

    def test_remove_with_no_logo_is_refused(self):
        resp = self.post_logo(self.required(), remove='1')
        self.assertIn(('error', 'This item has no logo to remove.'), self.messages_of(resp))

    def curate(self, item):
        with self.captureOnCommitCallbacks(execute=True):
            return lifecycle.curate(item, self.curator)

    def test_logo_survives_curation(self):
        item = self.in_curation()
        self.post_logo(item, file_bytes=png_bytes())
        self.curate(self.reload(item))
        item = self.reload(item)
        self.assertEqual(item.status, S.PUBLISHED)
        self.assertTrue(item.logo)
        self.assertTrue(self.exists(item.logo.name))

    def test_curated_item_without_pending_gets_the_live_logo(self):
        item = self.in_curation()
        self.curate(item)
        self.post_logo(item, file_bytes=png_bytes())
        item = self.reload(item)
        self.assertTrue(item.logo)
        self.assertFalse(item.pending_logo)
        self.assertTrue(item.live_logo)

    def test_requires_curator_scope(self):
        item = self.required()
        self.assertEqual(self.post_logo(item, user=self.stranger, file_bytes=png_bytes()).status_code, 403)
        self.assertFalse(self.reload(item).logo)

    def test_archived_item_is_refused(self):
        item = self.required()
        item.archived = True
        item.save()
        resp = self.post_logo(item, file_bytes=png_bytes())
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(self.reload(item).logo)

    def test_old_upload_action_is_gone(self):
        item = self.in_curation()
        resp = self.post_on_commit(item, 'upload_logo')
        self.assertNotEqual(resp.status_code, 302)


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
            item.status = S.PUBLISHED
            item.live_metadata, item.live_fingerprint = item.pending_metadata, item.pending_fingerprint
            item.pending_metadata, item.pending_fingerprint = None, ''
            item.save()
            resp = self.action(item, 'pull_in')
            self.assertEqual(resp.status_code, 302)
        self.assertEqual(calls, [NEW_URL, NEW_URL, LOGO_URL])
        self.assertTrue(self.reload(item).pending_logo)
