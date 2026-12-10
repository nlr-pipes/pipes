import re

from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import UserResourceBinding
from pipes.catalog.models import CatalogItem, CatalogItemStatus
from pipes.catalog.tests.factories import (
    bind, default_metadata, make_catalog, make_catalog_item, make_group, make_master,
    make_roles, make_user,
)
from pipes.domain.models import Entity, EntityVersion

S = CatalogItemStatus


def url(item, kind='catalog_model'):
    name = 'mycatalog_model_detail' if kind == 'catalog_model' else 'mycatalog_dataset_detail'
    return reverse(name, kwargs={'pk': item.pk})


def sidebar_link_is_active(html, href):
    """True if the left-sidebar `<a>` whose href is `href` carries the `active`
    class, regardless of label text (which varies by family/kind)."""
    match = re.search(rf'<a href="{re.escape(href)}" class="nav-link ([^"]*)"', html)
    return bool(match) and 'active' in match.group(1).split()


def new_master_version(entity, metadata):
    entity.versions.update(is_current=False)
    EntityVersion.objects.create(
        entity=entity, version=entity.versions.count() + 1, is_current=True, metadata=metadata)


class CatalogItemDetailBase(TestCase):
    def setUp(self):
        from pipes.family.models import Family, FamilyKind
        family, _ = Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'})
        FamilyKind.objects.update_or_create(
            family=family, kind='catalog_model',
            defaults={'label': 'Tool', 'label_plural': 'Tools'})
        make_roles()
        self.admin = make_user('admin')
        self.catalog = make_catalog('Cat', is_public=True, admin=self.admin)
        self.master = make_master('m1', owner=self.admin)


class AnonymousTests(CatalogItemDetailBase):
    def test_anonymous_can_view_public_live_item_and_sees_no_pending(self):
        live = default_metadata('m1')
        pending = dict(live, description='SECRET-PENDING-TEXT')
        item = make_catalog_item(
            self.catalog, self.master, status=S.VERSION_CURATED, live=live, pending=pending,
            approved_public=True)
        resp = self.client.get(url(item))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.context['is_public_view'])
        self.assertTrue(resp.context['left_sidebar_hidden'])
        self.assertNotContains(resp, 'SECRET-PENDING-TEXT')
        self.assertNotIn('pending_sections', resp.context)
        self.assertNotIn('master_changed', resp.context)
        self.assertContains(resp, 'Published At')
        self.assertNotContains(resp, 'Published By')

    def test_anonymous_404_for_live_but_not_public(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED)
        self.assertEqual(self.client.get(url(item)).status_code, 404)

    def test_anonymous_404_for_status_only_item(self):
        item = make_catalog_item(self.catalog, self.master)
        self.assertEqual(self.client.get(url(item)).status_code, 404)


class StatusOnlyTests(CatalogItemDetailBase):
    def test_bound_viewer_sees_status_only_page_without_metadata(self):
        pending = dict(default_metadata('m1'), description='SECRET-PENDING-TEXT')
        item = make_catalog_item(self.catalog, self.master, pending=pending)
        viewer = make_user('viewer')
        bind(viewer, self.catalog, 'Viewer')
        self.client.force_login(viewer)
        resp = self.client.get(url(item))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Curation Required')
        self.assertNotContains(resp, 'SECRET-PENDING-TEXT')
        self.assertIsNone(resp.context['live_sections'])
        self.assertNotIn('pending_sections', resp.context)
        self.assertIsNone(resp.context['whats_next'])

    def test_unbound_logged_in_404_for_status_only_item(self):
        item = make_catalog_item(self.catalog, self.master)
        self.client.force_login(make_user('stranger'))
        self.assertEqual(self.client.get(url(item)).status_code, 404)


class CuratorAndAdminTests(CatalogItemDetailBase):
    def test_curator_sees_pending_form_and_master_changed_notice_with_diff(self):
        item = make_catalog_item(self.catalog, self.master)
        curator = make_user('curator')
        bind(curator, self.catalog, 'Curator')
        changed = dict(default_metadata('m1'), description='master-new-desc')
        new_master_version(self.master, changed)
        self.client.force_login(curator)
        resp = self.client.get(url(item))
        self.assertEqual(resp.status_code, 200)
        ctx = resp.context
        self.assertTrue(ctx['can_curate'])
        self.assertTrue(ctx['master_changed'])
        self.assertEqual(
            ctx['master_diff'],
            [{'label': 'Description', 'before': 'desc', 'after': 'master-new-desc'}])
        # Curation Required: the pending copy is read only until curation starts.
        self.assertNotIn('identity_fields', ctx)
        self.assertContains(resp, 'id="pending-read-only-note"')
        self.assertNotContains(resp, 'id="curation-form"')
        item.status = S.IN_CURATION
        item.save(update_fields=['status'])
        resp = self.client.get(url(item))
        ctx = resp.context
        self.assertTrue(ctx['identity_fields'])
        self.assertEqual(ctx['pending_fingerprint'], item.pending_fingerprint)
        self.assertContains(resp, 'id="curation-form-fields"')
        self.assertContains(resp, f'<form method="post" action="/catalog/items/{item.pk}/action/"')
        self.assertContains(resp, 'master-new-desc')
        # A curator without an Entity binding cannot see the master.
        self.assertIsNone(ctx['master_url'])

    def test_catalog_admin_can_curate_from_the_item_page(self):
        item = make_catalog_item(self.catalog, self.master)
        self.client.force_login(self.admin)
        resp = self.client.get(url(item))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.context['can_curate'])
        self.assertTrue(resp.context['is_admin'])
        self.assertIn('pending_sections', resp.context)
        self.assertEqual(resp.context['whats_next']['role'], 'curator')
        self.assertContains(resp, 'id="curation-start-form"')

    def test_retired_master_shows_badge_and_hides_pull_in(self):
        item = make_catalog_item(self.catalog, self.master)
        new_master_version(self.master, dict(default_metadata('m1'), description='changed'))
        Entity.objects.filter(pk=self.master.pk).update(is_active=False)
        self.client.force_login(self.admin)
        resp = self.client.get(url(item))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.context['master_retired'])
        self.assertFalse(resp.context['master_changed'])
        self.assertContains(resp, 'Master retired')
        self.assertNotContains(resp, 'Pull in')

    def test_unsynced_family_renders_with_fallback_display(self):
        master = make_master('odd', family='no-such-family', owner=self.admin)
        item = make_catalog_item(self.catalog, master)
        curator = make_user('curator2')
        bind(curator, self.catalog, 'Curator')
        self.client.force_login(curator)
        resp = self.client.get(url(item))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['metadata_fields'] if 'metadata_fields' in resp.context else [], [])

    def test_archived_item_reachable_by_admin_only(self):
        item = make_catalog_item(self.catalog, self.master, archived=True)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url(item)).status_code, 200)
        viewer = make_user('v2')
        bind(viewer, self.catalog, 'Viewer')
        self.client.force_login(viewer)
        self.assertEqual(self.client.get(url(item)).status_code, 404)

    def test_viewer_without_pending_access_gets_no_tabs(self):
        live = dict(default_metadata('m1'), description='LIVE-DESC-TEXT')
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED,
                                 live=live, pending=dict(live, description='PENDING-SECRET'))
        viewer = make_user('tabviewer')
        bind(viewer, self.catalog, 'Viewer')
        self.client.force_login(viewer)
        resp = self.client.get(url(item))
        self.assertNotIn('version_changes', resp.context)
        self.assertNotContains(resp, 'id="version-tabs"')
        self.assertNotContains(resp, 'PENDING-SECRET')

    def test_status_only_viewer_sees_no_description(self):
        pending = dict(default_metadata('m1'), description='SECRET-DESC-TEXT')
        item = make_catalog_item(self.catalog, self.master, pending=pending)
        viewer = make_user('v4')
        bind(viewer, self.catalog, 'Viewer')
        self.client.force_login(viewer)
        self.assertNotContains(self.client.get(url(item)), 'SECRET-DESC-TEXT')

    def test_master_url_set_when_user_can_see_master(self):
        item = make_catalog_item(self.catalog, self.master)
        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.get(url(item)).context['master_url'],
            reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk}))

    def test_master_url_none_when_user_cannot_see_master(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED,
                                 approved_public=True)
        self.assertIsNone(self.client.get(url(item)).context['master_url'])


class RoutingAndKindTests(CatalogItemDetailBase):
    def test_existing_url_name_resolves_to_catalog_item_page(self):
        item = make_catalog_item(self.catalog, self.master)
        self.client.force_login(self.admin)
        self.assertEqual(url(item), f'/catalog/models/{item.pk}/')
        self.assertEqual(self.client.get(url(item)).status_code, 200)
        self.assertTemplateUsed(self.client.get(url(item)), 'catalog-item-detail.html')

    def test_dataset_kind_page_renders(self):
        ds = make_master('d1', kind='catalog_dataset', owner=self.admin)
        item = make_catalog_item(self.catalog, ds)
        self.client.force_login(self.admin)
        resp = self.client.get(url(item, 'catalog_dataset'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(url(item, 'catalog_dataset'), f'/catalog/datasets/{item.pk}/')

    def test_model_url_rejects_dataset_item(self):
        ds = make_master('d2', kind='catalog_dataset', owner=self.admin)
        item = make_catalog_item(self.catalog, ds)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url(item, 'catalog_model')).status_code, 404)

    def test_kind_label_comes_from_entity_family(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED,
                                 approved_public=True)
        resp = self.client.get(url(item))
        self.assertEqual(resp.context['kind_label'], 'Tool')

    def test_left_sidebar_highlights_catalogs_not_models(self):
        # The item page's url_name ('mycatalog_model_detail') contains the substring
        # 'catalog_model', which used to also light up the Configs section's Models
        # link — it should only highlight Catalogs.
        item = make_catalog_item(self.catalog, self.master)
        self.client.force_login(self.admin)
        html = self.client.get(url(item)).content.decode()
        self.assertTrue(sidebar_link_is_active(html, reverse('catalog_list')))
        self.assertFalse(sidebar_link_is_active(html, reverse('mycatalog_model_list')))

    def test_left_sidebar_highlights_catalogs_not_datasets(self):
        ds = make_master('d3', kind='catalog_dataset', owner=self.admin)
        item = make_catalog_item(self.catalog, ds)
        self.client.force_login(self.admin)
        html = self.client.get(url(item, 'catalog_dataset')).content.decode()
        self.assertTrue(sidebar_link_is_active(html, reverse('catalog_list')))
        self.assertFalse(sidebar_link_is_active(html, reverse('mycatalog_dataset_list')))

    def test_master_page_still_highlights_models_not_catalogs(self):
        # Unaffected by the item-page fix: the master page is a different url_name
        # ('mycatalog_model_master') and should keep highlighting Models.
        self.client.force_login(self.admin)
        html = self.client.get(
            reverse('mycatalog_model_master', kwargs={'entity_pk': self.master.pk})).content.decode()
        self.assertTrue(sidebar_link_is_active(html, reverse('mycatalog_model_list')))
        self.assertFalse(sidebar_link_is_active(html, reverse('catalog_list')))


class HistoryVisibilityTests(CatalogItemDetailBase):
    """Ruling F1: the History box renders only for viewers who pass can_see_pending."""

    def setUp(self):
        super().setUp()
        self.item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED)
        CatalogItem.objects.filter(pk=self.item.pk).update(
            note='2026-01-01 10:00 · Cora Curator · In Curation → Version Curated · "SECRET-COMMENT"')

    def assert_history(self, user, shown):
        self.client.force_login(user)
        resp = self.client.get(url(self.item))
        self.assertEqual(resp.status_code, 200)
        check = self.assertContains if shown else self.assertNotContains
        check(resp, 'curation-history')
        check(resp, 'SECRET-COMMENT')

    def test_plain_bound_viewer_sees_no_history(self):
        viewer = make_user('hviewer')
        bind(viewer, self.catalog, 'Viewer')
        self.assert_history(viewer, shown=False)

    def test_logged_in_viewer_of_public_catalog_sees_no_history(self):
        self.assert_history(make_user('houtsider'), shown=False)

    def test_curator_sees_history(self):
        curator = make_user('hcurator')
        bind(curator, self.catalog, 'Curator')
        self.assert_history(curator, shown=True)

    def test_catalog_admin_sees_history(self):
        self.assert_history(self.admin, shown=True)

    def test_superuser_sees_history(self):
        self.assert_history(make_user('hroot', superuser=True), shown=True)


class MasterDiffTests(CatalogItemDetailBase):
    """The master-changed notice's View diff lists only fields whose values differ."""

    def test_null_versus_missing_keys_are_not_listed(self):
        copy = dict(default_metadata('m1'), other={'k': 'v', 'misc': None},
                    requirements={'spatial': [{'name': 'z', 'years': None}]})
        master = dict(default_metadata('m1'), description='master-new-desc', other={'k': 'v'},
                      requirements={'spatial': [{'name': 'z'}]})
        item = make_catalog_item(self.catalog, self.master, pending=copy)
        new_master_version(self.master, master)
        self.client.force_login(self.admin)
        resp = self.client.get(url(item))
        self.assertTrue(resp.context['master_changed'])
        self.assertEqual([c['label'] for c in resp.context['master_diff']], ['Description'])
        self.assertRegex(resp.content.decode(), r'copy in\s+1 field\.')

    def test_storage_only_difference_explains_itself(self):
        copy = dict(default_metadata('m1'), other={'misc': None})
        item = make_catalog_item(self.catalog, self.master, pending=copy)
        new_master_version(self.master, dict(default_metadata('m1'), other={}))
        self.client.force_login(self.admin)
        resp = self.client.get(url(item))
        self.assertTrue(resp.context['master_changed'])
        self.assertEqual(resp.context['master_diff'], [])
        self.assertContains(resp, 'No values differ from this catalog')
        self.assertNotContains(resp, 'View diff')


class BreadcrumbTests(CatalogItemDetailBase):
    """The item page's path runs Catalog Space / Catalogs / <catalog> / <item>."""

    def crumbs(self, resp):
        import re
        html = resp.content.decode()
        nav = html[html.index('aria-label="breadcrumb"'):]
        nav = nav[:nav.index('</nav>')]
        return [re.sub(r'<[^>]+>|\\s+', ' ', li).strip() for li in re.findall(r'<li[^>]*>(.*?)</li>', nav, re.S)]

    def test_admin_path_links_the_catalog_to_its_browse_page(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED,
                                 live=default_metadata('m1'))
        self.client.force_login(self.admin)
        resp = self.client.get(url(item))
        crumbs = self.crumbs(resp)
        self.assertEqual(crumbs[:3], ['Catalog Space', 'Catalogs', 'Catalog [Cat]'])
        self.assertEqual(crumbs[3], 'Tool [m1]')
        self.assertContains(resp, f'href="{reverse("catalog_browse", args=[self.catalog.pk])}"')

    def test_non_admin_path_links_the_catalog_to_its_browse_page(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED,
                                 live=default_metadata('m1'))
        viewer = make_user('crumb_viewer')
        bind(viewer, self.catalog, 'Viewer')
        self.client.force_login(viewer)
        resp = self.client.get(url(item))
        self.assertEqual(self.crumbs(resp)[:3], ['Catalog Space', 'Catalogs', 'Catalog [Cat]'])
        self.assertContains(resp, f'href="{reverse("catalog_browse", args=[self.catalog.pk])}"')
