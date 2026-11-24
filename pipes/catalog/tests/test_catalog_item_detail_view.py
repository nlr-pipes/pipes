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
        viewer = make_user('schemaviewer')
        bind(viewer, self.catalog, 'Viewer')
        self.client.force_login(viewer)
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
        self.assertContains(resp, '<h5 class="catalog-item-section-head"><i class="fa-solid fa-table-list me-1" aria-hidden="true"></i>Metadata</h5>')
        # Full-width tabs, not two half-width columns.
        self.assertNotContains(resp, 'col-md-6')
        html = resp.content.decode()
        tabs = html[html.index('id="version-tabs"'):html.index('</ul>', html.index('id="version-tabs"'))]
        self.assertLess(tabs.index('id="version-tab-curated"'), tabs.index('id="version-tab-pending"'))
        self.assertLess(tabs.index('id="version-tab-pending"'), tabs.index('id="version-tab-changes"'))
        self.assertContains(resp, 'Under review, not visible to viewers.')
        self.assertContains(resp, 'What viewers see.')
        self.assertNotContains(resp, '>Live</h6>')

    def test_changes_tab_lists_differing_fields_and_opens_first(self):
        live = dict(default_metadata('m1'), description='LIVE-DESC-TEXT',
                    other={'k': 'LIVE-OTHER-VALUE', 'same': 'SAME-VALUE'})
        pending = dict(live, description='PENDING-DESC-TEXT',
                       other={'k': 'PENDING-OTHER-VALUE', 'same': 'SAME-VALUE'})
        item = make_catalog_item(self.catalog, self.master, status=S.CURATION_REQUIRED,
                                 live=live, pending=pending)
        self.client.force_login(self.admin)
        resp = self.client.get(url(item))
        self.assertEqual(
            [c['label'] for c in resp.context['version_changes']], ['Description', 'Other › K'])
        self.assertEqual(resp.context['version_tab'], 'changes')
        html = resp.content.decode()
        table = html[html.index('id="version-changes-table"'):]
        table = table[:table.index('</table>')]
        self.assertIn('Other › K', table)
        self.assertIn('LIVE-OTHER-VALUE', table)
        self.assertIn('PENDING-OTHER-VALUE', table)
        self.assertNotIn('SAME-VALUE', table)
        self.assertIn('class="nav-link active" id="version-tab-changes"', html)

    def test_pending_tab_opens_first_when_versions_match_or_while_editing(self):
        live = dict(default_metadata('m1'), description='SAME')
        item = make_catalog_item(self.catalog, self.master, status=S.CURATION_REQUIRED,
                                 live=live, pending=dict(live))
        self.client.force_login(self.admin)
        resp = self.client.get(url(item))
        self.assertEqual(resp.context['version_changes'], [])
        self.assertEqual(resp.context['version_tab'], 'pending')
        self.assertContains(resp, 'id="version-changes-none"')
        item.pending_metadata = dict(live, description='EDITED')
        item.status = S.IN_CURATION
        item.save(update_fields=['pending_metadata', 'status'])
        resp = self.client.get(url(item))
        self.assertTrue(resp.context['has_pending_form'])
        self.assertEqual(resp.context['version_tab'], 'pending')
        self.assertContains(resp, 'id="curation-form"')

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

    def test_pending_only_label_joins_metadata_title(self):
        item = make_catalog_item(self.catalog, self.master, status=S.IN_CURATION, live=None,
                                 pending=default_metadata('m1'))
        self.client.force_login(self.admin)
        html = self.client.get(url(item)).content.decode()
        title = html[html.index('catalog-item-section-head'):]
        title = title[:title.index('</h5>')]
        self.assertIn('Pending version', title)
        self.assertIn('(under review, not visible to viewers)', title)
        # Not repeated as a separate heading above the form.
        self.assertNotIn('<h6 class="fw-semibold mb-2">Pending version', html)
        self.assertIn('id="curation-form-fields" class="card mb-3"', html)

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
    def test_private_view_summary_shows_publication_row_once(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED,
                                 approved_public=True)
        self.client.force_login(self.admin)
        html = self.client.get(url(item)).content.decode()
        summary = html[html.index('id="catalog-item-meta"'):]
        summary = summary[:summary.index('</dl>')]
        self.assertIn('<dt>Public</dt>', summary)
        self.assertIn('k-status-public">Approved Public</span>', summary)
        # One borderless line: no separate publication strip, no duplicated "Published By".
        self.assertNotIn('Published By', summary)
        self.assertNotIn('catalog-pub-status', html)

    def test_description_sits_under_title_not_in_metadata_column(self):
        live = dict(default_metadata('m1'), description='TOP-DESCRIPTION-TEXT')
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED, live=live)
        self.client.force_login(self.admin)
        html = self.client.get(url(item)).content.decode()
        self.assertLess(html.index('TOP-DESCRIPTION-TEXT'), html.index('id="catalog-item-meta"'))
        start = html.index('Metadata</h5>')
        metadata_column = html[start:html.index('<div class="col-lg-4">', start)]
        self.assertNotIn('TOP-DESCRIPTION-TEXT', metadata_column)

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


class CurationPanelAndAccessTests(CatalogItemDetailBase):
    """Curation progress runs top to bottom in the right column, What's next sits in
    the step it belongs to, and the "Your access" card names roles and abilities."""

    def html(self, user, item):
        self.client.force_login(user)
        return self.client.get(url(item)).content.decode()

    @staticmethod
    def step_html(html, marker):
        """The markup of one stepper step, from `marker` to the next step."""
        start = html.index(marker)
        nxt = html.find('<li class="curation-step ', start)
        return html[start:nxt if nxt != -1 else html.index('id="curation-public-approval"', start)]

    def test_progress_and_access_are_in_the_right_column(self):
        curator = make_user('panelcurator')
        bind(curator, self.catalog, 'Curator')
        item = make_catalog_item(self.catalog, self.master, status=S.CURATION_REQUIRED)
        html = self.html(curator, item)
        right = html[html.index('<div class="col-lg-4">'):]
        self.assertIn('id="curation-progress"', right)
        self.assertIn('id="curation-access"', right)
        left = html[:html.index('<div class="col-lg-4">')]
        self.assertNotIn('id="curation-progress"', left)

    def test_whats_next_in_current_step_and_actions_in_the_step_they_lead_to(self):
        curator = make_user('stepcurator')
        bind(curator, self.catalog, 'Curator')
        item = make_catalog_item(self.catalog, self.master, status=S.IN_CURATION)
        html = self.html(curator, item)
        current = self.step_html(html, 'aria-current="step"')
        self.assertIn('In Curation', current)
        self.assertIn('>Current</span>', current)
        self.assertIn('id="curation-whats-next"', current)
        self.assertIn('Started by', current)
        curated = self.step_html(html, '<span class="curation-step-label">Version Curated</span>')
        self.assertIn('>Not started</span>', curated)
        self.assertIn('form="curation-form" name="action" value="curate"', curated)
        self.assertIn('form="curation-form" name="action" value="return"', curated)
        # The pending form keeps Save only; status buttons live in the steps.
        form = html[html.index('id="curation-form"'):]
        form = form[:form.index('</form>')]
        self.assertIn('value="save"', form)
        self.assertNotIn('value="curate"', form)

    def test_start_curation_button_sits_in_the_in_curation_step(self):
        curator = make_user('startcurator')
        bind(curator, self.catalog, 'Curator')
        item = make_catalog_item(self.catalog, self.master, status=S.CURATION_REQUIRED)
        html = self.html(curator, item)
        step = self.step_html(html, '<span class="curation-step-label">In Curation</span>')
        self.assertIn('id="curation-start-form"', step)
        self.assertIn('name="action" value="start"', step)
        self.assertIn('Start curation', step)
        self.assertNotIn('id="curation-form"', html)
        added = self.step_html(html, '<span class="curation-step-label">Curation Required</span>')
        self.assertIn('Added to catalog <strong>Cat</strong>', added)
        self.assertIn('Added by', added)

    def test_public_approval_is_its_own_card_after_progress(self):
        curator = make_user('pubstepcurator')
        bind(curator, self.catalog, 'Curator')
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED)
        html = self.html(curator, item)
        right = html[html.index('<div class="col-lg-4">'):]
        self.assertLess(right.index('id="curation-access"'), right.index('id="curation-progress"'))
        self.assertLess(right.index('id="curation-progress"'), right.index('id="curation-public-approval"'))
        card = right[right.index('id="curation-public-approval"'):]
        self.assertIn('Not approved', card)
        self.assertIn('id="curation-whats-next"', card)
        self.assertIn('form="curation-live-form"', card)
        self.assertIn('id="id_approve_public_btn"', card)

    def test_approved_public_card_shows_who_and_when(self):
        from django.utils import timezone
        curator = make_user('approvedviewer')
        bind(curator, self.catalog, 'Curator')
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED, approved_public=True)
        item.published_by = self.admin
        item.published_at = timezone.now()
        item.save(update_fields=['published_by', 'published_at'])
        html = self.html(curator, item)
        card = html[html.index('id="curation-public-approval"'):]
        self.assertIn('Approved by', card)
        self.assertIn(self.admin.email, card)
        # The card's button opens a confirm modal, which submits the action.
        self.assertIn('data-bs-target="#clear-public-modal"', card)
        self.assertIn('value="clear_public"', html)

    def test_access_card_lists_group_role_and_curation_ability(self):
        curator = make_user('accesscurator')
        membership = bind(curator, self.catalog, 'Curator')
        item = make_catalog_item(self.catalog, self.master, status=S.CURATION_REQUIRED)
        html = self.html(curator, item)
        card = html[html.index('id="curation-access"'):]
        self.assertIn(membership.group.name, card)
        self.assertIn('Catalog &quot;Cat&quot;', card)
        self.assertIn('>Curator</span>', card)
        self.assertIn('Curate this item', card)
        self.assertNotIn('Add, archive or remove items', card)
        self.assertNotIn('fa-xmark text-danger', card)

    def test_catalog_admin_access_card_allows_curation(self):
        item = make_catalog_item(self.catalog, self.master, status=S.CURATION_REQUIRED)
        html = self.html(self.admin, item)
        card = html[html.index('id="curation-access"'):]
        self.assertIn('Curate this item', card[:card.index('</ul>')])
        self.assertIn('Direct (creator)', html)
        self.assertIn('value="start"', html)
        self.assertNotIn('Admin does not include curation', html)

    def test_editor_is_told_which_role_curates(self):
        editor = make_user('cateditor')
        bind(editor, self.catalog, 'Editor')
        item = make_catalog_item(self.catalog, self.master, status=S.CURATION_REQUIRED)
        html = self.html(editor, item)
        card = html[html.index('id="curation-access"'):]
        card = card[:card.index('</div>\n</div>')]
        # Abilities the editor lacks are left out of the card entirely.
        self.assertNotIn('Curate this item', card)
        self.assertNotIn('fa-xmark', card)
        self.assertIn('View this item. Curating or editing it needs a role', card)
        self.assertNotIn('value="start"', html)

    def test_superuser_is_labelled_and_can_act(self):
        root = make_user('root', superuser=True)
        item = make_catalog_item(self.catalog, self.master, status=S.CURATION_REQUIRED)
        html = self.html(root, item)
        self.assertIn('>Superuser</span>You can do everything here', html)
        self.assertIn('id="curation-start-form"', html)


class ItemPageLayoutTests(CatalogItemDetailBase):
    """Header actions, section order, the Curation tabs, the Approved Public card and the
    version name (ADR 0029 §9)."""

    def setUp(self):
        super().setUp()
        self.curator = make_user('layoutcurator')
        bind(self.curator, self.catalog, 'Curator')

    def html(self, user, item):
        self.client.force_login(user)
        return self.client.get(url(item)).content.decode()

    def test_go_back_then_actions_dropdown_with_master_and_remove(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED)
        html = self.html(self.admin, item)
        self.assertLess(html.index('Go back'), html.index('id="item-actions"'))
        menu = html[html.index('id="item-actions"'):]
        menu = menu[:menu.index('</ul>')]
        self.assertIn('View master version', menu)
        self.assertIn('Remove from catalog', menu)
        self.assertIn(f'data-bs-target="#remove-item-modal-{item.pk}"', menu)

    def test_actions_dropdown_hidden_without_master_or_admin_rights(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED)
        html = self.html(self.curator, item)
        self.assertNotIn('id="item-actions"', html)
        self.assertIn('Go back', html)

    def test_team_contacts_sit_under_the_metadata_title(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED)
        html = self.html(self.curator, item)
        main = html[:html.index('<div class="col-lg-4">')]
        self.assertLess(main.index('Metadata</h5>'), main.index('Team, Authors'))
        self.assertLess(main.index('Team, Authors'), main.index('k-detail-table'))

    def test_history_is_a_tab_in_the_curation_card(self):
        item = make_catalog_item(self.catalog, self.master, status=S.CURATION_REQUIRED)
        html = self.html(self.curator, item)
        card = html[html.index('id="curation-progress"'):html.index('id="curation-public-approval"')]
        self.assertIn('id="curation-tab-progress"', card)
        self.assertIn('id="curation-tab-history"', card)
        self.assertIn('id="curation-pane-history"', card)
        self.assertEqual(html.count('id="curation-history"'), 1)

    def test_viewer_without_history_rights_gets_no_history_tab(self):
        viewer = make_user('tabviewer')
        bind(viewer, self.catalog, 'Viewer')
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED)
        html = self.html(viewer, item)
        self.assertNotIn('id="curation-tab-history"', html)
        self.assertNotIn('id="curation-history"', html)

    def test_approved_public_card_is_purple_with_a_serious_button(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED)
        html = self.html(self.curator, item)
        card = html[html.index('id="curation-public-approval"'):]
        head = card[:card.index('</div>')]
        self.assertIn('k-public-header', head)
        self.assertIn('Approved Public</span>', head)
        self.assertNotIn('(optional)', head)
        self.assertRegex(card, r'id="id_approve_public_btn" class="btn btn-public w-100" disabled')
        self.assertIn('<i class="fa-solid fa-globe me-1"></i>Approve Public', card)
        self.assertIn('class="btn btn-sm btn-public"', html)  # the confirm modal's button

    def test_withdraw_curation_sits_in_the_version_curated_step(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED)
        html = self.html(self.curator, item)
        start = html.index('<span class="curation-step-label">Version Curated</span>')
        step = html[start:html.index('id="curation-public-approval"')]
        self.assertIn('form="curation-live-form" name="action" value="withdraw"', step)
        main = html[:html.index('<div class="col-lg-4">')]
        self.assertNotIn('value="withdraw"', main)

    def test_version_name_shown_and_editable_by_curator(self):
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED)
        item.version_name = '2026.1'
        item.save(update_fields=['version_name'])
        html = self.html(self.curator, item)
        self.assertIn('<span class="catalog-item-version-name">2026.1</span>', html)
        self.assertIn('id="version-name-form"', html)
        self.assertIn('value="set_version_name"', html)

    def test_header_strip_labels_catalog_status_and_version(self):
        group = make_group(self.catalog, 'NLR')
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED, group=group)
        html = self.html(self.curator, item)
        strip = html[html.index('id="catalog-item-meta"'):]
        strip = strip[:strip.index('id="version-name-form"')]
        labels = ('<dt>Version</dt>', '<dt>Catalog</dt>', '<dt>Status</dt>', '<dt>Public</dt>')
        positions = [strip.index(label) for label in labels]
        self.assertEqual(positions, sorted(positions))  # Version comes first
        self.assertIn('>Cat</a>', strip)
        self.assertIn('NLR', strip)
        self.assertIn('class="k-status-badge k-status-curated">Version Curated', strip)
        title = html[:html.index('id="catalog-item-meta"')]
        self.assertNotIn('Version Curated', title[title.rindex('<h4'):])

    def test_version_name_read_only_for_viewer(self):
        viewer = make_user('versionviewer')
        bind(viewer, self.catalog, 'Viewer')
        item = make_catalog_item(self.catalog, self.master, status=S.VERSION_CURATED)
        html = self.html(viewer, item)
        self.assertIn('Not set', html)
        self.assertNotIn('id="version-name-form"', html)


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
