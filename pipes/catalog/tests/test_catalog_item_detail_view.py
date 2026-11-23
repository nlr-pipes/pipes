from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import UserResourceBinding
from pipes.catalog.models import CatalogItem
from pipes.catalog.tests.factories import (
    bind, default_metadata, make_catalog, make_catalog_item, make_group, make_master,
    make_roles, make_user,
)
from pipes.domain.models import Entity, EntityVersion

S = CatalogItem.Status


def url(item, kind='catalog_model'):
    name = 'mycatalog_model_detail' if kind == 'catalog_model' else 'mycatalog_dataset_detail'
    return reverse(name, kwargs={'pk': item.pk})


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
            [{'field': 'description', 'catalog': 'desc', 'master': 'master-new-desc'}])
        self.assertTrue(ctx['identity_fields'])
        self.assertEqual(ctx['pending_fingerprint'], item.pending_fingerprint)
        self.assertContains(resp, 'id="curation-form-fields"')
        self.assertContains(resp, f'<form method="post" action="/catalog/items/{item.pk}/action/"')
        self.assertContains(resp, 'master-new-desc')
        # A curator without an Entity binding cannot see the master.
        self.assertIsNone(ctx['master_url'])

    def test_admin_non_curator_sees_pending_readonly_and_waiting_on_message(self):
        item = make_catalog_item(self.catalog, self.master)
        self.client.force_login(self.admin)
        resp = self.client.get(url(item))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.context['can_curate'])
        self.assertTrue(resp.context['is_admin'])
        self.assertIn('pending_sections', resp.context)
        self.assertNotIn('identity_fields', resp.context)
        self.assertContains(resp, 'Waiting on Curators')
        self.assertNotContains(resp, 'id="curation-form-fields"')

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

    def test_unsynced_family_tells_curator_why_metadata_cannot_be_edited(self):
        master = make_master('odd', family='no-such-family', owner=self.admin)
        item = make_catalog_item(self.catalog, master)
        curator = make_user('curator3')
        bind(curator, self.catalog, 'Curator')
        self.client.force_login(curator)
        resp = self.client.get(url(item))
        self.assertContains(
            resp,
            "No schema is registered for family &#x27;no-such-family&#x27;. Metadata cannot be "
            "edited until the family is synced (run the sync_families management command).")

    def test_unsynced_family_message_hidden_from_non_curator(self):
        master = make_master('odd', family='no-such-family', owner=self.admin)
        item = make_catalog_item(self.catalog, master)
        self.client.force_login(self.admin)
        self.assertNotContains(self.client.get(url(item)), 'No schema is registered')

    def test_archived_item_reachable_by_admin_only(self):
        item = make_catalog_item(self.catalog, self.master, archived=True)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url(item)).status_code, 200)
        viewer = make_user('v2')
        bind(viewer, self.catalog, 'Viewer')
        self.client.force_login(viewer)
        self.assertEqual(self.client.get(url(item)).status_code, 404)

    def test_live_and_pending_both_render(self):
        live = dict(default_metadata('m1'), description='LIVE-DESC-TEXT',
                    other={'k': 'LIVE-OTHER-VALUE'})
        pending = dict(live, description='PENDING-DESC-TEXT', other={'k': 'PENDING-OTHER-VALUE'})
        new_master_version(self.master, pending)  # master matches pending: no diff table
        item = make_catalog_item(self.catalog, self.master, status=S.CURATION_REQUIRED,
                                 live=live, pending=pending)
        self.client.force_login(self.admin)
        resp = self.client.get(url(item))
        self.assertFalse(resp.context['master_changed'])
        self.assertContains(resp, 'LIVE-OTHER-VALUE')
        self.assertContains(resp, 'PENDING-OTHER-VALUE')
        self.assertContains(resp, 'LIVE-DESC-TEXT')
        self.assertContains(resp, 'PENDING-DESC-TEXT')
        self.assertContains(resp, 'col-md-6', count=2)
        self.assertContains(resp, '<h6 class="fw-semibold mb-2">Live</h6>')
        self.assertContains(resp, '<h6 class="fw-semibold mb-2">Pending</h6>')

    def test_logged_in_viewer_sees_live_description(self):
        live = dict(default_metadata('m1'), description='LIVE-DESC-TEXT')
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED, live=live)
        viewer = make_user('v3')
        bind(viewer, self.catalog, 'Viewer')
        self.client.force_login(viewer)
        self.assertContains(self.client.get(url(item)), 'LIVE-DESC-TEXT')

    def test_list_description_renders_each_paragraph(self):
        live = dict(default_metadata('m1'), description=['PARA-ONE', 'PARA-TWO'])
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED, live=live)
        self.client.force_login(self.admin)
        resp = self.client.get(url(item))
        self.assertContains(resp, 'PARA-ONE')
        self.assertContains(resp, 'PARA-TWO')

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


class PublicationAndTeamTests(CatalogItemDetailBase):
    def test_private_view_shows_all_four_publication_fields(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED,
                                 approved_public=True)
        self.client.force_login(self.admin)
        resp = self.client.get(url(item))
        for text in ('Approved Public', 'Approved Public By', 'Published At', 'Published By'):
            self.assertContains(resp, text)

    def test_authors_render_in_team_contacts_section(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED,
                                 approved_public=True)
        resp = self.client.get(url(item))
        self.assertContains(resp, 'Team, Authors')
        self.assertContains(resp, 'A Author')


class ApprovePublicSafeguardTests(CatalogItemDetailBase):
    """ADR 0023 safeguards on the Approve Public controls."""

    def setUp(self):
        super().setUp()
        self.curator = make_user('pubcurator')
        bind(self.curator, self.catalog, 'Curator')
        self.client.force_login(self.curator)

    def test_live_actions_disclaimer_links_and_approve_button_starts_disabled(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED)
        html = self.client.get(url(item)).content.decode()
        disclaimer = reverse('publication_disclaimer')
        self.assertIn(
            f'<a href="{disclaimer}" target="_blank" rel="noopener noreferrer">Publication Disclaimer</a>',
            html)
        self.assertIn('has obtained the approval from your organization and with proper license', html)
        self.assertRegex(html, r'<button type="button" id="id_approve_public_btn"[^>]*\sdisabled\b')
        # The checked checkbox is what enables the button.
        self.assertIn("document.getElementById('id_approve_public_btn').disabled = !this.checked", html)

    def test_approve_public_post_goes_through_a_confirm_modal(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED)
        html = self.client.get(url(item)).content.decode()
        # The visible button only opens the modal; the modal's button submits.
        self.assertIn('data-bs-target="#approve-public-modal"', html)
        self.assertIn('id="approve-public-modal"', html)
        self.assertIn('visible to anyone on the public internet', html)
        self.assertRegex(
            html,
            r'<button type="submit" form="curation-live-form" name="action" value="approve_public"')
        self.assertNotRegex(html, r'<button type="submit" name="action" value="approve_public"')

    def test_curate_disclaimer_links_when_item_is_public(self):
        item = make_catalog_item(self.catalog, self.master, status=S.IN_CURATION,
                                 approved_public=True)
        html = self.client.get(url(item)).content.decode()
        disclaimer = reverse('publication_disclaimer')
        self.assertIn(
            f'<a href="{disclaimer}" target="_blank" rel="noopener noreferrer">Publication Disclaimer</a>, so this new version stays Approved Public',
            html)
        self.assertIn('has obtained the approval from your organization and with proper license', html)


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
