"""The master's stored logo, its page and its hand-off to catalog copies (ADR 0040 §1, §5).

The network seam `pipes.catalog.helpers.logo._http_get` is always patched."""
import io
import os
import tempfile
from unittest.mock import patch

from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from pipes.catalog.helpers import lifecycle
from pipes.catalog.helpers.logo import LogoError
from pipes.catalog.views.CatalogItemDetailView import _master_diff
from pipes.family.utils import get_catalog_schema_class
from pipes.catalog.helpers.logo import current_master_logo, prepare_master_logo
from pipes.catalog.models import CatalogItem
from pipes.domain.models import EntityVersion
from pipes.catalog.tests.factories import (
    bind, default_metadata, make_catalog, make_master, make_roles, make_user,
)

HTTP_GET = 'pipes.catalog.helpers.logo._http_get'
URL = 'https://example.com/logo.png'
SVG = (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 4 4"><rect width="4" height="4"/></svg>')


def png_bytes(colour='red'):
    buf = io.BytesIO()
    Image.new('RGB', (4, 4), colour).save(buf, 'PNG')
    return buf.getvalue()


class MasterLogoBase(TestCase):
    def setUp(self):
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
        self.editor = make_user('editor')
        self.viewer = make_user('viewer')
        self.stranger = make_user('stranger')
        self.master = make_master('m1', owner=self.admin, metadata=default_metadata('m1'))
        bind(self.editor, self.master, 'Editor')
        bind(self.viewer, self.master, 'Viewer')
        self.url = reverse('mycatalog_model_master_logo', kwargs={'entity_pk': self.master.pk})
        self.page = reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk})

    def exists(self, name):
        return bool(name) and os.path.exists(os.path.join(self.tmp.name, name))

    def post(self, user=None, file_bytes=None, name='logo.png', **data):
        self.client.force_login(user or self.editor)
        if file_bytes is not None:
            data['logo_file'] = SimpleUploadedFile(name, file_bytes, content_type='image/png')
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(self.url, data)

    def messages_of(self, resp):
        return [(m.level_tag, m.message) for m in get_messages(resp.wsgi_request)]

    def meta(self):
        return self.master.current_version.metadata

    def row(self):
        """The current version when it holds an image, else None."""
        version = EntityVersion.objects.get(entity=self.master, is_current=True)
        return version if version.logo else None


class MasterLogoViewTests(MasterLogoBase):
    def test_upload_stores_image_and_writes_hosted_url_into_current_version(self):
        versions = self.master.versions.count()
        resp = self.post(file_bytes=png_bytes())
        self.assertRedirects(resp, self.page, fetch_redirect_response=False)
        row = self.row()
        self.assertTrue(self.exists(row.logo.name))
        self.assertEqual(self.meta()['logo_url'], f'http://testserver{row.logo.url}')
        self.assertEqual(self.master.versions.count(), versions)
        self.assertEqual(self.master.current_version.updated_by, self.editor)
        self.assertTrue(current_master_logo(self.master))

    def test_url_is_downloaded_and_recorded(self):
        with patch(HTTP_GET, return_value=png_bytes()) as get:
            self.post(logo_url=f' {URL} ')
        get.assert_called_once_with(URL)
        self.assertEqual(self.meta()['logo_url'], URL)
        self.assertTrue(self.exists(self.row().logo.name))

    def test_svg_upload_is_stored_as_svg(self):
        self.post(file_bytes=SVG, name='logo.svg')
        self.assertTrue(self.row().logo.name.endswith('.svg'))

    def test_failed_download_changes_nothing_and_suggests_upload(self):
        self.post(file_bytes=png_bytes('red'))
        before = (self.row().logo.name, self.meta()['logo_url'])
        with patch(HTTP_GET, side_effect=LogoError('The logo could not be downloaded.')):
            resp = self.post(logo_url=URL)
        self.assertIn(('error', 'The logo could not be downloaded. Download the image and use Upload file instead.'),
                      self.messages_of(resp))
        self.assertEqual((self.row().logo.name, self.meta()['logo_url']), before)

    def test_replacing_deletes_the_old_file(self):
        self.post(file_bytes=png_bytes('red'))
        old = self.row().logo.name
        self.post(file_bytes=png_bytes('green'))
        self.assertNotEqual(old, self.row().logo.name)
        self.assertFalse(self.exists(old))

    def test_remove_clears_image_file_and_logo_url(self):
        self.post(file_bytes=png_bytes())
        name = self.row().logo.name
        resp = self.post(remove='1')
        self.assertIsNone(self.row())
        self.assertFalse(self.exists(name))
        self.assertNotIn('logo_url', self.meta())
        self.assertIn(('success', 'The logo was removed from the master.'), self.messages_of(resp))

    def test_remove_with_nothing_to_remove_is_an_error(self):
        resp = self.post(remove='1')
        self.assertIn(('error', 'This master has no logo to remove.'), self.messages_of(resp))

    def test_remove_clears_a_logo_url_that_has_no_stored_image(self):
        version = self.master.current_version
        version.metadata = {**version.metadata, 'logo_url': URL}
        version.save()
        self.post(remove='1')
        self.assertNotIn('logo_url', self.meta())

    def test_empty_form_is_refused(self):
        resp = self.post()
        self.assertIn(('error', 'Choose an image file or enter a logo URL.'), self.messages_of(resp))

    def test_viewer_and_stranger_are_refused(self):
        for user in (self.viewer, self.stranger):
            self.assertEqual(self.post(user=user, file_bytes=png_bytes()).status_code, 403)
        self.assertIsNone(self.row())

    def test_retired_master_is_not_found(self):
        self.master.is_active = False
        self.master.save()
        self.assertEqual(self.post(file_bytes=png_bytes()).status_code, 404)

    def test_wrong_kind_is_not_found(self):
        dataset = make_master('d1', kind='catalog_dataset', owner=self.admin)
        self.client.force_login(self.admin)
        url = reverse('mycatalog_model_master_logo', kwargs={'entity_pk': dataset.pk})
        self.assertEqual(self.client.post(url, {'remove': '1'}).status_code, 404)

    def test_get_is_not_allowed(self):
        self.client.force_login(self.editor)
        self.assertEqual(self.client.get(self.url).status_code, 405)


class MasterPageTests(MasterLogoBase):
    def get(self, user):
        self.client.force_login(user)
        return self.client.get(self.page).content.decode()

    def test_editor_sees_the_logo_block_above_team_contacts(self):
        html = self.get(self.editor)
        self.assertIn('id="master-logo-edit"', html)
        self.assertIn('id="master-logo-form"', html)
        self.assertIn(self.url, html)
        self.assertIn('data-logo-tab="file"', html)
        self.assertLess(html.index('id="master-logo-edit"'), html.index('Team, Authors'))

    def test_viewer_sees_the_image_but_no_edit_controls(self):
        self.post(file_bytes=png_bytes())
        html = self.get(self.viewer)
        self.assertIn('id="master-logo-view"', html)
        self.assertIn(self.row().logo.url, html)
        self.assertNotIn('master-logo-form', html)

    def test_viewer_sees_no_logo_block_without_a_logo(self):
        html = self.get(self.viewer)
        self.assertNotIn('master-logo', html)

    def test_editor_block_shows_the_current_image_and_remove(self):
        self.post(file_bytes=png_bytes())
        html = self.get(self.editor)
        self.assertIn(self.row().logo.url, html)
        self.assertIn('name="remove" value="1"', html)


class HandOffToCopiesTests(MasterLogoBase):
    def setUp(self):
        super().setUp()
        self.catalog = make_catalog('Cat', admin=self.admin)

    def test_prepare_uses_the_stored_image_without_downloading(self):
        self.post(file_bytes=png_bytes())
        with patch(HTTP_GET) as get:
            result = prepare_master_logo(self.master)
        get.assert_not_called()
        self.assertIsNone(result.error)
        self.assertEqual(result.url, self.meta()['logo_url'])
        self.assertTrue(result.file)

    def test_prepare_with_no_logo_is_empty(self):
        result = prepare_master_logo(self.master)
        self.assertEqual(result.url, '')
        self.assertIsNone(result.file)

    def test_adding_to_a_catalog_copies_the_stored_image_into_its_own_file(self):
        self.post(file_bytes=png_bytes())
        with patch(HTTP_GET) as get, self.captureOnCommitCallbacks(execute=True):
            item = lifecycle.add_to_catalog(
                self.catalog, self.master, self.admin, logo=prepare_master_logo(self.master))
        get.assert_not_called()
        item = CatalogItem.objects.get(pk=item.pk)
        self.assertTrue(item.pending_logo)
        self.assertNotEqual(item.pending_logo.name, self.row().logo.name)
        self.assertTrue(self.exists(item.pending_logo.name))
        self.assertTrue(self.exists(self.row().logo.name))

    def test_changing_the_master_logo_does_not_touch_an_existing_copy(self):
        self.post(file_bytes=png_bytes('red'))
        with self.captureOnCommitCallbacks(execute=True):
            item = lifecycle.add_to_catalog(
                self.catalog, self.master, self.admin, logo=prepare_master_logo(self.master))
        before = CatalogItem.objects.get(pk=item.pk).pending_logo.name
        self.post(file_bytes=png_bytes('green'))
        self.assertEqual(CatalogItem.objects.get(pk=item.pk).pending_logo.name, before)
        self.assertTrue(self.exists(before))


class DeleteMasterTests(MasterLogoBase):
    def delete(self):
        self.client.force_login(self.admin)
        url = reverse('mycatalog_model_master_delete', kwargs={'entity_pk': self.master.pk})
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(url)

    def test_deleting_a_master_no_copy_holds_deletes_its_logo_file(self):
        self.post(file_bytes=png_bytes())
        name = self.row().logo.name
        self.delete()
        self.assertFalse(self.exists(name))

    def test_retiring_a_master_keeps_its_logo(self):
        catalog = make_catalog('Cat', admin=self.admin)
        self.post(file_bytes=png_bytes())
        name = self.row().logo.name
        with self.captureOnCommitCallbacks(execute=True):
            lifecycle.add_to_catalog(catalog, self.master, self.admin)
        self.delete()
        self.assertTrue(self.exists(name))
        self.assertIsNotNone(self.row())


class MasterLogoChangeReachesCopiesTests(MasterLogoBase):
    """A master logo change is a master metadata change: the copy shows the master-changed notice
    with the `logo_url` row in its diff, and Pull in master brings the new image."""

    def setUp(self):
        super().setUp()
        self.catalog = make_catalog('Cat', admin=self.admin)
        self.post(file_bytes=png_bytes('red'))
        with self.captureOnCommitCallbacks(execute=True):
            item = lifecycle.add_to_catalog(
                self.catalog, self.master, self.admin, logo=prepare_master_logo(self.master))
            item = lifecycle.start_curation(item, self.admin)
            self.item = lifecycle.curate(item, self.admin)
        self.item = CatalogItem.objects.get(pk=self.item.pk)

    def test_no_notice_before_the_master_logo_changes(self):
        self.assertFalse(lifecycle.master_changed(self.item))

    def test_new_master_logo_raises_the_notice_and_the_diff_names_logo_url(self):
        old_url = self.meta()['logo_url']
        self.post(file_bytes=png_bytes('green'))
        item = CatalogItem.objects.get(pk=self.item.pk)
        self.assertTrue(lifecycle.master_changed(item))
        diff = _master_diff(item, item.live_metadata, get_catalog_schema_class('default', 'catalog_model'))
        self.assertEqual([c['label'] for c in diff], ['Logo Url'])
        self.assertEqual(diff[0]['before'], old_url)
        self.assertEqual(diff[0]['after'], self.meta()['logo_url'])

    def test_removing_the_master_logo_raises_the_notice_too(self):
        self.post(remove='1')
        self.assertTrue(lifecycle.master_changed(CatalogItem.objects.get(pk=self.item.pk)))

    def test_pull_in_brings_the_new_image_and_clears_the_notice(self):
        self.post(file_bytes=png_bytes('green'))
        item = CatalogItem.objects.get(pk=self.item.pk)
        old_live = item.logo.name
        with self.captureOnCommitCallbacks(execute=True):
            item = lifecycle.pull_in(item, self.admin, logo=prepare_master_logo(self.master))
        item = CatalogItem.objects.get(pk=item.pk)
        self.assertTrue(item.pending_logo)
        self.assertEqual(item.logo.name, old_live)  # the live image waits for curation
        self.assertFalse(lifecycle.master_changed(item))
        self.assertEqual(item.pending_metadata['logo_url'], self.meta()['logo_url'])
