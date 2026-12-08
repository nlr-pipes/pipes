"""Logo display with default-icon fallback, and the logo controls (ADR 0040 §5, §7)."""
import io
import tempfile

from django.core.files.base import ContentFile
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from pipes.catalog.models import CatalogItemStatus
from pipes.catalog.tests.factories import (
    bind, default_metadata, make_catalog, make_catalog_item, make_group, make_master,
    make_roles, make_user,
)

S = CatalogItemStatus


def png():
    buf = io.BytesIO()
    Image.new('RGB', (4, 4), 'red').save(buf, 'PNG')
    return ContentFile(buf.getvalue())


class LogoDisplayBase(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        override = override_settings(MEDIA_ROOT=tmp.name)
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
        self.viewer = make_user('viewer')
        self.catalog = make_catalog('Cat', is_public=True, admin=self.admin)
        bind(self.curator, self.catalog, 'Curator')
        bind(self.viewer, self.catalog, 'Viewer')
        self.group = make_group(self.catalog, 'G1')
        self.master = make_master('m1', owner=self.admin)

    def logo(self, obj, field='logo'):
        getattr(obj, field).save('l.png', png(), save=True)

    def curated(self, **kw):
        return make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED,
                                 approved_public=True, **kw)

    def get(self, name, *args, user=None, query=''):
        if user is not None:
            self.client.force_login(user)
        return self.client.get(reverse(name, args=args) + query)


class ItemPageTests(LogoDisplayBase):
    def test_item_logo_shown(self):
        item = self.curated()
        self.logo(item)
        html = self.get('mycatalog_model_detail', item.pk, user=self.viewer).content.decode()
        self.assertIn('class="catalog-logo-img"', html)
        self.assertIn(item.logo.url, html)

    def test_group_logo_fallback_on_item_page(self):
        self.logo(self.group)
        item = self.curated(group=self.group)
        html = self.get('mycatalog_model_detail', item.pk, user=self.viewer).content.decode()
        self.assertIn(self.group.logo.url, html)

    def test_default_icon_when_no_logos(self):
        item = self.curated()
        html = self.get('mycatalog_model_detail', item.pk, user=self.viewer).content.decode()
        self.assertNotIn('catalog-logo-img', html)
        self.assertIn('fa-cube', html)

    def test_listings_do_not_use_group_logo(self):
        self.logo(self.group)
        self.curated(group=self.group)
        for view in ('grid', 'list'):
            browse = self.get('catalog_browse', self.catalog.pk, user=self.viewer,
                              query=f'?view={view}').content.decode()
            # The group header shows the group logo once; the item row keeps the default icon.
            self.assertEqual(browse.count(self.group.logo.url), 1, view)
            self.assertIn('fa-cube', browse, view)
        listing = self.get('mycatalog_model_list', query='?view=grid').content.decode()
        self.assertNotIn(self.group.logo.url, listing)

    def test_status_only_row_shows_default_icon(self):
        item = make_catalog_item(self.catalog, self.master, status=S.CURATION_REQUIRED)
        self.logo(item)  # stored file, but no live copy: the guard must hide it
        self.assertFalse(item.has_live)
        page = self.get('mycatalog_model_detail', item.pk, user=self.viewer).content.decode()
        self.assertNotIn('catalog-logo-img', page)
        self.assertNotIn(item.logo.url, page)
        browse = self.get('catalog_browse', self.catalog.pk, user=self.viewer).content.decode()
        self.assertNotIn('catalog-logo-img', browse)
        self.assertNotIn(item.logo.url, browse)
        self.assertIn('fa-cube', browse)

    def test_anonymous_sees_logo_only_for_live_approved_item(self):
        item = self.curated()
        self.logo(item)
        anon = self.get('mycatalog_model_detail', item.pk).content.decode()
        self.assertIn(item.logo.url, anon)
        listing = self.get('mycatalog_model_list', query='?view=grid').content.decode()
        self.assertIn(item.logo.url, listing)
        item.approved_public = False
        item.save()
        self.assertEqual(self.get('mycatalog_model_detail', item.pk).status_code, 404)
        self.assertNotIn(item.logo.url, self.get('mycatalog_model_list', query='?view=grid').content.decode())

    def test_anonymous_never_sees_pending_logo(self):
        item = self.curated(pending=default_metadata('m1'))
        self.logo(item, 'pending_logo')
        anon = self.get('mycatalog_model_detail', item.pk).content.decode()
        self.assertNotIn(item.pending_logo.url, anon)

    def test_pending_logo_shown_on_pending_tab_to_curator_only(self):
        item = self.curated(pending=default_metadata('m1'))
        self.logo(item, 'pending_logo')
        curator = self.get('mycatalog_model_detail', item.pk, user=self.curator).content.decode()
        self.assertIn(item.pending_logo.url, curator)
        viewer = self.get('mycatalog_model_detail', item.pk, user=self.viewer).content.decode()
        self.assertNotIn(item.pending_logo.url, viewer)

    def test_logo_not_loaded_notice_with_reload_button(self):
        meta = default_metadata('m1')
        meta['logo_url'] = 'https://example.com/l.png'
        item = make_catalog_item(self.catalog, self.master, status=S.IN_CURATION, pending=meta)
        html = self.get('mycatalog_model_detail', item.pk, user=self.curator).content.decode()
        self.assertIn('id="logo-not-loaded"', html)
        self.assertIn('value="reload_logo"', html)
        self.logo(item, 'pending_logo')
        html = self.client.get(reverse('mycatalog_model_detail', args=[item.pk])).content.decode()
        self.assertNotIn('id="logo-not-loaded"', html)
        self.assertNotIn('value="reload_logo"', html)

    def test_logo_edit_is_on_the_item_page_at_any_status_above_team_contacts(self):
        for status in (S.CURATION_REQUIRED, S.IN_CURATION):
            item = make_catalog_item(self.catalog, self.master, status=status,
                                     pending=default_metadata('m1'))
            html = self.get('mycatalog_model_detail', item.pk, user=self.curator).content.decode()
            self.assertIn('id="item-logo-edit"', html)
            self.assertIn('id="item-logo-form"', html)
            self.assertIn('enctype="multipart/form-data"', html)
            self.assertIn(reverse('catalog_item_logo', args=[item.pk]), html)
            self.assertNotIn('upload_logo', html)
            self.assertNotIn('upload-logo-form', html)
            item.delete()

    def test_logo_edit_hidden_from_viewers(self):
        item = make_catalog_item(self.catalog, self.master, status=S.IN_CURATION,
                                 pending=default_metadata('m1'))
        html = self.get('mycatalog_model_detail', item.pk, user=self.viewer).content.decode()
        self.assertNotIn('item-logo-edit', html)


class CatalogLogoTests(LogoDisplayBase):
    def test_group_logo_in_browse_group_header(self):
        self.logo(self.group)
        self.curated(group=self.group)
        for user in (self.viewer, None):
            self.client.logout()
            html = self.get('catalog_browse', self.catalog.pk, user=user).content.decode()
            self.assertIn('catalog-group-logo', html)
            self.assertIn(f'src="{self.group.logo.url}" alt="G1"', html)

    def test_browse_group_logos_add_no_queries(self):
        g2 = make_group(self.catalog, 'G2')
        self.curated(group=self.group)
        make_catalog_item(self.catalog, make_master('m2', owner=self.admin),
                          status=S.VERSION_CURATED, approved_public=True, group=g2)
        self.client.force_login(self.viewer)
        url = reverse('catalog_browse', args=[self.catalog.pk])
        self.client.get(url)
        with CaptureQueriesContext(connection) as without:
            self.client.get(url)
        self.logo(self.group)
        self.logo(g2)
        with CaptureQueriesContext(connection) as with_logos:
            html = self.client.get(url).content.decode()
        self.assertEqual(html.count('catalog-group-logo'), 2)
        self.assertEqual(len(with_logos), len(without))

    def test_no_group_logo_in_browse_group_header_when_unset(self):
        self.curated(group=self.group)
        html = self.get('catalog_browse', self.catalog.pk, user=self.viewer).content.decode()
        self.assertIn('G1', html)
        self.assertNotIn('catalog-group-logo', html)
        self.assertNotIn('catalog-logo-img', html)

    def test_catalog_logo_in_list_manage_and_browse_headers(self):
        self.logo(self.catalog)
        self.curated()
        url = self.catalog.logo.url
        for name, args in (('catalog_list', ()), ('catalog_detail', (self.catalog.pk,)),
                           ('catalog_browse', (self.catalog.pk,))):
            html = self.get(name, *args, user=self.admin).content.decode()
            self.assertIn(url, html, name)

    def test_group_and_catalog_logo_forms_for_admin_only(self):
        self.curated(group=self.group)
        html = self.get('catalog_detail', self.catalog.pk, user=self.admin).content.decode()
        post_url = reverse('catalog_logo', args=[self.catalog.pk])
        self.assertIn(f'action="{post_url}"', html)
        self.assertIn('enctype="multipart/form-data"', html)
        self.assertIn('value="catalog"', html)
        self.assertIn(f'value="group:{self.group.pk}"', html)
        self.logo(self.catalog)
        html = self.get('catalog_detail', self.catalog.pk, user=self.admin).content.decode()
        self.assertIn('name="remove" value="1"', html)
        html = self.get('catalog_detail', self.catalog.pk, user=self.viewer).content.decode()
        self.assertNotIn(post_url, html)

    def test_catalog_logo_row_sits_under_description_with_one_source_at_a_time(self):
        html = self.get('catalog_detail', self.catalog.pk, user=self.admin).content.decode()
        description = html.index('id="catalog-description-input"')
        logo_row = html.index('>Logo</td>')
        visibility = html.index('>Visibility</td>')
        self.assertLess(description, logo_row)
        self.assertLess(logo_row, visibility)
        self.assertNotIn('fa-image', html)
        # Controls sit in the info table but post to their own form (never nested in catalog-edit-form).
        self.assertIn('name="logo_file"', html)
        self.assertIn('form="catalog-logo-form"', html)
        self.assertIn('id="catalog-logo-form"', html)
        # Two tabs: Upload file (default, left) and Image URL.
        self.assertIn('data-logo-tab="url"', html)
        self.assertIn('data-logo-tab="file"', html)
        self.assertIn('https://example.com/logo.png', html)
        self.assertIn('>Save</button>', html)
        self.assertIn('choose a file', html)
        # Upload file is the default tab (left); the URL input is disabled until its tab opens.
        self.assertLess(html.index('data-logo-tab="file"'), html.index('data-logo-tab="url"'))
        url_input = html[html.index('name="logo_url"') - 80: html.index('name="logo_url"') + 300]
        self.assertIn('disabled', url_input)

    def test_remove_logo_button_only_when_a_logo_is_set(self):
        html = self.get('catalog_detail', self.catalog.pk, user=self.admin).content.decode()
        self.assertNotIn('name="remove" value="1"', html)
        self.assertNotIn('Remove logo', html)
        self.logo(self.catalog)
        html = self.get('catalog_detail', self.catalog.pk, user=self.admin).content.decode()
        self.assertIn('Remove logo', html)
        self.assertIn('name="remove" value="1"', html)

    def test_logo_row_not_shown_to_non_admins(self):
        html = self.get('catalog_detail', self.catalog.pk, user=self.viewer).content.decode()
        self.assertNotIn('>Logo</td>', html)
        self.assertNotIn('name="logo_file"', html)


class MasterPageTests(LogoDisplayBase):
    def setUp(self):
        super().setUp()
        meta = default_metadata('m1')
        meta['logo_url'] = 'https://example.com/master-logo.png'
        self.master = make_master('m2', owner=self.admin, metadata=meta)

    def test_master_page_shows_logo_url_as_text(self):
        html = self.get('mycatalog_model_master', self.master.pk, user=self.admin).content.decode()
        self.assertIn('https://example.com/master-logo.png', html)
        self.assertNotIn('catalog-logo-img', html)

    def test_master_edit_form_has_logo_field(self):
        html = self.get('mycatalog_model_master_edit', self.master.pk, user=self.admin).content.decode()
        self.assertIn('name="logo_url"', html)
