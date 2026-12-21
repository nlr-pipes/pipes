from unittest.mock import patch

from django.conf import settings
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership
from pipes.catalog.helpers import lifecycle
from pipes.catalog.helpers.fingerprint import metadata_fingerprint
from pipes.catalog.models import CatalogItem, CatalogItemStatus
from pipes.catalog.tests.factories import (
    bind, default_metadata, make_catalog, make_catalog_item, make_group, make_master,
    make_roles, make_user,
)

S = CatalogItemStatus


def action_url(item):
    return reverse('catalog_item_action', kwargs={'pk': item.pk})


def detail_url(item):
    return reverse('mycatalog_model_detail', kwargs={'pk': item.pk})


class ActionBase(TestCase):
    def setUp(self):
        from pipes.family.models import Family
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'})
        make_roles()
        self.admin = make_user('admin')
        self.curator = make_user('curator')
        self.curator.first_name, self.curator.last_name = 'Cura', 'Tor'
        self.curator.save()
        self.catalog = make_catalog('Cat', admin=self.admin)
        bind(self.curator, self.catalog, 'Curator')
        self.master = make_master('m1', owner=self.admin)

    def item(self, **kw):
        return make_catalog_item(self.catalog, self.master, **kw)

    def reload(self, item):
        return CatalogItem.objects.get(pk=item.pk)

    def post(self, item, action, user=None, **extra):
        self.client.force_login(user or self.curator)
        data = {'action': action, 'expected_status': item.status,
                'pending_fingerprint': item.pending_fingerprint,
                'pending_content_fingerprint': metadata_fingerprint(item.pending_metadata)}
        data.update(extra)
        return self.client.post(action_url(item), data)

    def form(self, item, **overrides):
        meta = item.pending_metadata or {}
        data = {'name': meta.get('name', 'm1'), 'catalog_schema': 'default_catalog_model',
                'type': meta.get('type', 'Capacity Expansion'),
                'description': meta.get('description', 'desc'), 'version_name': 'v1'}
        data.update(overrides)
        return data


class PermissionTests(ActionBase):
    def test_anonymous_post_redirects_to_login(self):
        item = self.item()
        resp = self.client.post(action_url(item), {'action': 'start'})
        self.assertEqual(resp.status_code, 302)
        self.assertIn('login', resp.url)

    def test_get_not_allowed(self):
        item = self.item()
        self.client.force_login(self.curator)
        self.assertEqual(self.client.get(action_url(item)).status_code, 405)

    def test_non_curator_post_forbidden(self):
        item = self.item()
        viewer = make_user('viewer')
        bind(viewer, self.catalog, 'Viewer')
        resp = self.post(item, 'start', user=viewer)
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(self.reload(item).status, S.UNCURATED)

    def test_catalog_admin_can_curate(self):
        item = self.item()
        resp = self.post(item, 'start', user=self.admin)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self.reload(item).status, S.IN_CURATION)

    def test_group_admin_curates_only_that_groups_items(self):
        ga, gb = make_group(self.catalog, 'A'), make_group(self.catalog, 'B')
        group_admin = make_user('groupadmin')
        bind(group_admin, ga, 'Admin')
        in_a = make_catalog_item(self.catalog, make_master('in-a'), group=ga)
        in_b = make_catalog_item(self.catalog, make_master('in-b'), group=gb)
        ungrouped = make_catalog_item(self.catalog, make_master('loose'))
        self.assertEqual(self.post(in_a, 'start', user=group_admin).status_code, 302)
        self.assertEqual(self.post(in_b, 'start', user=group_admin).status_code, 403)
        self.assertEqual(self.post(ungrouped, 'start', user=group_admin).status_code, 403)

    def test_viewer_and_editor_cannot_curate(self):
        item = self.item()
        for role in ('Viewer', 'Editor'):
            user = make_user(f'catalog-{role.lower()}')
            bind(user, self.catalog, role)
            self.assertEqual(self.post(item, 'start', user=user).status_code, 403)

    def test_group_curator_cannot_act_on_other_group_item(self):
        ga, gb = make_group(self.catalog, 'A'), make_group(self.catalog, 'B')
        scoped = make_user('scoped')
        bind(scoped, ga, 'Curator')
        item_a, item_b = self.item(group=ga), make_catalog_item(
            self.catalog, make_master('m2', owner=self.admin), group=gb)
        self.assertEqual(self.post(item_a, 'start', user=scoped, **self.form(item_a)).status_code, 302)
        self.assertEqual(self.post(item_b, 'start', user=scoped).status_code, 403)
        self.assertEqual(self.reload(item_b).status, S.UNCURATED)

    def test_group_curator_cannot_act_on_ungrouped_item(self):
        ga = make_group(self.catalog, 'A')
        scoped = make_user('scoped')
        bind(scoped, ga, 'Curator')
        item = self.item()
        self.assertEqual(self.post(item, 'start', user=scoped).status_code, 403)

    def test_ungrouped_scope_curator_acts_on_ungrouped_only(self):
        from pipes.catalog.models import CatalogUngroupedScope
        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        ug = make_user('ug')
        bind(ug, scope, 'Curator')
        grouped = make_catalog_item(
            self.catalog, make_master('m2', owner=self.admin),
            group=make_group(self.catalog, 'A'))
        ungrouped = self.item()
        self.assertEqual(self.post(ungrouped, 'start', user=ug, **self.form(ungrouped)).status_code, 302)
        self.assertEqual(self.post(grouped, 'start', user=ug, **self.form(grouped)).status_code, 403)

    def test_superuser_allowed(self):
        item = self.item()
        resp = self.post(item, 'start', user=make_user('root', superuser=True), **self.form(item))
        self.assertEqual(resp.status_code, 302)

    def test_missing_item_404(self):
        self.client.force_login(self.curator)
        resp = self.client.post(reverse('catalog_item_action', kwargs={'pk': 99999}),
                                {'action': 'start'})
        self.assertEqual(resp.status_code, 404)


class FlowTests(ActionBase):
    def test_save_updates_pending_only_not_live_not_master(self):
        live = default_metadata('m1')
        pending = dict(live)
        item = self.item(status=S.IN_CURATION, live=live, pending=pending)
        master_before = self.master.current_version.metadata
        fp = item.pending_fingerprint
        resp = self.post(item, 'save', **self.form(item, description='new text'))
        self.assertRedirects(resp, detail_url(item), fetch_redirect_response=False)
        after = self.reload(item)
        self.assertEqual(after.pending_metadata['description'], 'new text')
        self.assertEqual(after.live_metadata, live)
        self.assertEqual(after.status, S.IN_CURATION)
        self.assertEqual(after.pending_fingerprint, fp)
        self.master.current_version.refresh_from_db()
        self.assertEqual(self.master.current_version.metadata, master_before)

    def test_save_with_no_authors_succeeds_for_model_and_dataset(self):
        dataset_master = make_master('d1', kind='catalog_dataset', owner=self.admin)
        cases = [
            (self.master, 'mycatalog_model_detail', self.form),
            (dataset_master, 'mycatalog_dataset_detail', lambda item, **o: {
                'name': 'd1', 'catalog_schema': 'default_catalog_dataset',
                'description': 'desc', 'version': '1.0.0', **o}),
        ]
        for master, detail_name, form in cases:
            with self.subTest(kind=master.kind):
                pending = {**master.current_version.metadata, 'authors': []}
                item = make_catalog_item(self.catalog, master, S.IN_CURATION, pending=pending)
                resp = self.post(item, 'save', **form(item, description='saved without authors'))
                self.assertRedirects(resp, reverse(detail_name, kwargs={'pk': item.pk}),
                                     fetch_redirect_response=False)
                after = self.reload(item)
                self.assertEqual(after.pending_metadata['description'], 'saved without authors')
                self.assertEqual(after.pending_metadata['authors'], [])

    def test_save_before_curation_starts_is_refused(self):
        item = self.item()
        resp = self.post(item, 'save', **self.form(item, description='too early'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Start curation before you edit the pending version.')
        self.assertEqual(self.reload(item).pending_metadata['description'], 'desc')

    def test_start_then_curate_flow_releases_live(self):
        item = self.item()
        # Start never reads form fields: the pending copy is read only until curation starts.
        self.post(item, 'start', **self.form(item, description='ignored'))
        item = self.reload(item)
        self.assertEqual(item.status, S.IN_CURATION)
        self.assertEqual(item.pending_metadata['description'], 'desc')
        resp = self.post(item, 'curate', comment='ok', **self.form(item, description='edited'))
        self.assertEqual(resp.status_code, 302)
        item = self.reload(item)
        self.assertEqual(item.status, S.PUBLISHED)
        self.assertEqual(item.live_metadata['description'], 'edited')
        self.assertIsNone(item.pending_metadata)
        self.assertEqual(item.curated_by, self.curator)
        self.assertTrue(item.note.splitlines()[-1].endswith('· "ok"'))

    def test_return_moves_back_to_uncurated(self):
        item = self.item(status=S.IN_CURATION)
        self.post(item, 'return', **self.form(item))
        self.assertEqual(self.reload(item).status, S.UNCURATED)

    def test_curate_skipping_in_curation_shows_error(self):
        item = self.item()
        resp = self.post(item, 'curate', **self.form(item))
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'catalog-item-detail.html')
        self.assertContains(resp, 'Move it to In Curation first.')
        self.assertEqual(self.reload(item).status, S.UNCURATED)

    def test_failed_transition_rolls_back_metadata_edit(self):
        item = self.item()
        self.post(item, 'curate', **self.form(item, description='sneaky'))
        self.assertEqual(self.reload(item).pending_metadata['description'], 'desc')

    def test_withdraw_clears_public(self):
        item = self.item(status=S.PUBLISHED, approved_public=True)
        self.post(item, 'withdraw', comment='bug')
        after = self.reload(item)
        self.assertFalse(after.approved_public)
        self.assertIsNone(after.live_metadata)
        self.assertEqual(after.status, S.UNCURATED)

    def test_pull_in_replaces_pending(self):
        item = self.item(status=S.IN_CURATION)
        version = self.master.current_version
        version.metadata = dict(version.metadata, description='from master')
        version.save()
        self.post(item, 'pull_in')
        after = self.reload(item)
        self.assertEqual(after.pending_metadata['description'], 'from master')
        self.assertEqual(after.status, S.UNCURATED)

    def test_discard_requires_comment(self):
        live = default_metadata('m1')
        item = self.item(status=S.IN_CURATION, live=live, pending=dict(live, description='x'))
        resp = self.post(item, 'discard', comment='  ')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Add a note explaining why')
        self.assertTrue(self.reload(item).has_pending)
        resp = self.post(item, 'discard', comment='not needed')
        self.assertEqual(resp.status_code, 302)
        after = self.reload(item)
        self.assertFalse(after.has_pending)
        self.assertEqual(after.status, S.PUBLISHED)

    def test_unknown_action_rerenders_with_error(self):
        item = self.item()
        resp = self.post(item, 'explode')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Unknown action')

    def test_success_message_shown(self):
        item = self.item()
        self.client.force_login(self.curator)
        resp = self.client.post(action_url(item), {
            'action': 'start', 'expected_status': item.status,
            'pending_fingerprint': item.pending_fingerprint,
            'pending_content_fingerprint': metadata_fingerprint(item.pending_metadata),
            **self.form(item)}, follow=True)
        self.assertTrue(any('In Curation' in str(m) for m in resp.context['messages']))


class VersionNameTests(ActionBase):
    def test_curator_sets_and_clears_version_name_with_history(self):
        item = self.item(status=S.PUBLISHED)
        resp = self.post(item, 'set_version_name', version_name='  2026.1  march  ')
        self.assertEqual(resp.status_code, 302)
        item = self.reload(item)
        self.assertEqual(item.version_name, '2026.1 march')
        self.assertIn('Version name set to "2026.1 march"', item.note.splitlines()[-1])
        self.post(item, 'set_version_name', version_name='')
        item = self.reload(item)
        self.assertEqual(item.version_name, '')
        self.assertIn('Version name cleared', item.note.splitlines()[-1])

    def test_unchanged_version_name_is_refused(self):
        item = self.item(status=S.PUBLISHED)
        resp = self.post(item, 'set_version_name', version_name='')
        self.assertContains(resp, 'The version name is unchanged.')

    def test_viewer_cannot_set_version_name(self):
        viewer = make_user('vn-viewer')
        bind(viewer, self.catalog, 'Viewer')
        item = self.item(status=S.PUBLISHED)
        resp = self.post(item, 'set_version_name', user=viewer, version_name='x')
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(self.reload(item).version_name, '')


class StaleTests(ActionBase):
    def test_post_with_stale_pending_fingerprint_is_rejected(self):
        item = self.item(status=S.IN_CURATION)
        resp = self.post(item, 'save', pending_fingerprint='0' * 64,
                         **self.form(item, description='lost'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'This item changed since you opened it. Reload and try again.')
        self.assertEqual(self.reload(item).pending_metadata['description'], 'desc')

    def test_missing_pending_fingerprint_is_rejected(self):
        item = self.item(status=S.IN_CURATION)
        self.client.force_login(self.curator)
        resp = self.client.post(action_url(item), {
            'action': 'save', 'expected_status': item.status, **self.form(item)})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'This item changed since you opened it')

    def test_post_with_stale_expected_status_is_rejected(self):
        item = self.item(status=S.IN_CURATION)
        self.client.force_login(self.curator)
        resp = self.client.post(action_url(item), {
            'action': 'curate', 'expected_status': S.UNCURATED,
            'pending_fingerprint': item.pending_fingerprint, **self.form(item)})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'This item changed since you opened it. Reload and try again.')
        self.assertEqual(self.reload(item).status, S.IN_CURATION)

    def test_missing_expected_status_is_rejected(self):
        item = self.item()
        self.client.force_login(self.curator)
        resp = self.client.post(action_url(item), {'action': 'start'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.reload(item).status, S.UNCURATED)

    def test_archived_item_refused(self):
        item = self.item(archived=True)
        resp = self.post(item, 'start', **self.form(item))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'This item is archived. Restore it first.')


class ConcurrentEditTests(ActionBase):
    def test_second_curator_save_with_stale_content_is_rejected(self):
        item = self.item(status=S.IN_CURATION)
        stale_fp = metadata_fingerprint(item.pending_metadata)
        self.post(item, 'save', **self.form(item, description='curator B'))
        resp = self.post(item, 'save', pending_content_fingerprint=stale_fp,
                         **self.form(item, description='curator A'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'This item changed since you opened it. Reload and try again.')
        self.assertEqual(self.reload(item).pending_metadata['description'], 'curator B')

    def test_curate_after_other_curator_saved_is_rejected(self):
        item = self.item(status=S.IN_CURATION)
        stale_fp = metadata_fingerprint(item.pending_metadata)
        self.post(item, 'save', **self.form(item, description='curator B'))
        resp = self.post(item, 'curate', pending_content_fingerprint=stale_fp,
                         **self.form(item, description='curator A'))
        self.assertContains(resp, 'This item changed since you opened it')
        after = self.reload(item)
        self.assertEqual(after.status, S.IN_CURATION)
        self.assertIsNone(after.live_metadata)

    def test_discard_with_stale_content_is_rejected(self):
        live = default_metadata('m1')
        item = self.item(status=S.IN_CURATION, live=live, pending=dict(live, description='x'))
        resp = self.post(item, 'discard', comment='why', pending_content_fingerprint='0' * 64)
        self.assertContains(resp, 'This item changed since you opened it')
        self.assertTrue(self.reload(item).has_pending)

    def test_missing_content_fingerprint_is_rejected(self):
        item = self.item(status=S.IN_CURATION)
        self.client.force_login(self.curator)
        resp = self.client.post(action_url(item), {
            'action': 'save', 'expected_status': item.status,
            'pending_fingerprint': item.pending_fingerprint, **self.form(item)})
        self.assertContains(resp, 'This item changed since you opened it')

    def test_page_renders_content_fingerprint(self):
        item = self.item(status=S.IN_CURATION)
        self.client.force_login(self.curator)
        resp = self.client.get(detail_url(item))
        self.assertContains(
            resp, f'name="pending_content_fingerprint" value="{metadata_fingerprint(item.pending_metadata)}"')


class ValidationTests(ActionBase):
    def test_invalid_metadata_rerenders_with_validation_errors(self):
        item = self.item(status=S.IN_CURATION)
        resp = self.post(item, 'save', **self.form(item, name='', description='changed'))
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'catalog-item-detail.html')
        self.assertTrue(resp.context['error'])
        self.assertEqual(self.reload(item).pending_metadata['description'], 'desc')

    def test_unsynced_family_save_refused_with_sync_message(self):
        entity = make_master('m3', family='nonexistent_family', owner=self.admin)
        item = make_catalog_item(self.catalog, entity, status=S.IN_CURATION)
        resp = self.post(item, 'save', **self.form(item))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'No schema is registered for family')
        self.assertContains(resp, 'nonexistent_family')
        self.assertContains(resp, 'sync_families')

    def test_error_rerender_shows_attempted_values_in_form(self):
        item = self.item(status=S.IN_CURATION)
        resp = self.post(item, 'save', **self.form(item, name='', description='typed-by-curator'))
        self.assertContains(resp, 'typed-by-curator')
        self.assertContains(resp, 'id="curation-form-fields"')


class PublicApprovalTests(ActionBase):
    def setUp(self):
        super().setUp()
        self.curator.email = 'curator@example.com'
        self.curator.save()

    def curated(self, **kw):
        return self.item(status=S.PUBLISHED, **kw)

    def test_approve_public_requires_disclaimer(self):
        item = self.curated()
        resp = self.post(item, 'approve_public')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Agree to the Publication Disclaimers')
        self.assertFalse(self.reload(item).approved_public)
        self.assertEqual(len(mail.outbox), 0)

    def test_approve_public_sends_email_once(self):
        item = self.curated()
        resp = self.post(item, 'approve_public', agree_publication_disclaimer='1', verified_org_license='1')
        self.assertEqual(resp.status_code, 302)
        after = self.reload(item)
        self.assertTrue(after.approved_public)
        self.assertEqual(after.published_by, self.curator)
        self.assertIsNotNone(after.published_at)
        # One message: To the approver, the item's contact (default metadata author) in Cc.
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ['curator@example.com'])
        self.assertEqual(sent.cc, ['a@example.com'])
        self.assertEqual(sent.content_subtype, 'html')
        self.assertEqual(sent.bcc, [])
        self.assertIn('m1', sent.body)

    def test_approve_public_requires_the_verification_box_too(self):
        item = self.curated()
        resp = self.post(item, 'approve_public', agree_publication_disclaimer='1')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'verification box')
        self.assertFalse(self.reload(item).approved_public)
        self.assertEqual(len(mail.outbox), 0)

    def test_page_shows_the_verification_checkbox_not_a_bare_warning(self):
        item = self.curated()
        self.client.force_login(self.curator)
        page = self.client.get(detail_url(item))
        self.assertContains(page, 'name="verified_org_license"')
        self.assertContains(page, 'I have verified that this resource')

    def test_approve_public_requires_published(self):
        item = self.item(status=S.IN_CURATION)
        resp = self.post(item, 'approve_public', agree_publication_disclaimer='1', verified_org_license='1')
        self.assertContains(resp, 'Only a Published item can be approved for public.')
        self.assertFalse(self.reload(item).approved_public)

    def test_approving_twice_does_not_restamp_or_resend(self):
        item = self.curated()
        self.post(item, 'approve_public', agree_publication_disclaimer='1', verified_org_license='1')
        first = self.reload(item)
        resp = self.post(first, 'approve_public', agree_publication_disclaimer='1', verified_org_license='1')
        self.assertContains(resp, 'already approved for public')
        self.assertEqual(self.reload(item).published_at, first.published_at)
        # One message with the contact in Cc; the second click sends nothing more.
        self.assertEqual(len(mail.outbox), 1)

    def test_email_failure_does_not_block_save(self):
        item = self.curated()
        with patch('pipes.notification.helpers.approval.public_approval.EmailMessage.send',
                   side_effect=Exception('smtp down')):
            resp = self.post(item, 'approve_public', agree_publication_disclaimer='1', verified_org_license='1')
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(self.reload(item).approved_public)

    def test_clear_public(self):
        item = self.curated(approved_public=True)
        resp = self.post(item, 'clear_public', comment='pulled')
        self.assertEqual(resp.status_code, 302)
        after = self.reload(item)
        self.assertFalse(after.approved_public)
        self.assertIsNone(after.published_by)
        self.assertEqual(len(mail.outbox), 0)

    def test_clear_public_on_non_public_item_errors(self):
        item = self.curated()
        resp = self.post(item, 'clear_public')
        self.assertContains(resp, 'not approved for public')

    def _public_in_curation(self):
        item = self.curated()
        item = lifecycle.set_approved_public(item, self.curator, True)
        version = self.master.current_version
        version.metadata = dict(version.metadata, description='v2')
        version.save()
        item = lifecycle.pull_in(item, self.curator)
        item = lifecycle.start_curation(item, self.curator)
        mail.outbox.clear()
        return item

    def test_curate_public_item_without_agreement_clears_public_no_email(self):
        item = self._public_in_curation()
        self.post(item, 'curate', **self.form(item))
        after = self.reload(item)
        self.assertEqual(after.status, S.PUBLISHED)
        self.assertFalse(after.approved_public)
        self.assertEqual(len(mail.outbox), 0)

    def test_curate_public_item_with_agreement_keeps_public_and_emails(self):
        item = self._public_in_curation()
        self.post(item, 'curate', agree_publication_disclaimer='1', verified_org_license='1', **self.form(item))
        after = self.reload(item)
        self.assertTrue(after.approved_public)
        # Re-curating an already public item emails the approver only, not the contacts.
        self.assertEqual([m.to for m in mail.outbox], [['curator@example.com']])

    def test_first_approval_notifies_contacts(self):
        item = self.curated()
        self.post(item, 'approve_public', agree_publication_disclaimer='1', verified_org_license='1')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].cc, ['a@example.com'])

    def test_recuration_of_public_item_does_not_notify_contacts_but_still_emails_approver(self):
        item = self._public_in_curation()
        self.post(item, 'curate', agree_publication_disclaimer='1', verified_org_license='1', **self.form(item))
        self.assertEqual([m.to for m in mail.outbox], [['curator@example.com']])
        self.assertEqual(mail.outbox[0].cc, [])

    def test_curate_requires_a_version_name_when_there_is_none(self):
        item = self.item(status=S.IN_CURATION)
        resp = self.post(item, 'curate', **self.form(item, version_name='  '))
        self.assertContains(resp, 'Enter a version name')
        after = self.reload(item)
        self.assertEqual(after.status, S.IN_CURATION)
        self.assertEqual(after.version_name, '')

    def test_failed_publish_keeps_the_typed_version_name_in_the_box(self):
        item = self.item(status=S.IN_CURATION)
        resp = self.post(item, 'curate', **self.form(item, name='', version_name='my-own-name'))
        self.assertContains(resp, 'value="my-own-name"')
        self.assertNotContains(resp, 'value="cat-')

    def test_curate_sets_the_given_version_name(self):
        item = self.item(status=S.IN_CURATION)
        self.post(item, 'curate', **self.form(item, version_name='  cat   2026-12-21 '))
        after = self.reload(item)
        self.assertEqual(after.status, S.PUBLISHED)
        self.assertEqual(after.version_name, 'cat 2026-12-21')
        self.assertIn('Version name set to', after.note)

    def test_curate_keeps_an_existing_version_name_and_needs_no_input(self):
        item = self.item(status=S.IN_CURATION)
        item.version_name = 'kept'
        item.save()
        self.post(item, 'curate', **self.form(item, version_name=''))
        after = self.reload(item)
        self.assertEqual(after.status, S.PUBLISHED)
        self.assertEqual(after.version_name, 'kept')

    def test_publish_step_shows_a_required_prefilled_version_input_only_without_a_name(self):
        item = self.item(status=S.IN_CURATION)
        self.client.force_login(self.curator)
        page = self.client.get(detail_url(item))
        self.assertContains(page, 'id="id_publish_version_name"')
        self.assertContains(page, 'required value="cat-')
        item.version_name = 'named'
        item.save()
        page = self.client.get(detail_url(item))
        self.assertNotContains(page, 'id="id_publish_version_name"')

    def test_plain_curate_sends_no_email(self):
        item = self.item(status=S.IN_CURATION)
        self.post(item, 'curate', **self.form(item))
        self.assertEqual(len(mail.outbox), 0)


class PageFormTests(ActionBase):
    def get(self, item, user=None):
        self.client.force_login(user or self.curator)
        return self.client.get(detail_url(item))

    def test_archived_item_renders_read_only_without_form(self):
        item = self.item(archived=True)
        resp = self.get(item)
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, f'action="{action_url(item)}"')
        self.assertNotContains(resp, 'id="curation-form-fields"')


class LegacyRedirectTests(ActionBase):
    def test_legacy_edit_url_redirects_301_to_item_page(self):
        item = self.item()
        self.client.force_login(self.admin)
        resp = self.client.get(reverse('mycatalog_model_edit', kwargs={'pk': item.pk}))
        self.assertEqual(resp.status_code, 301)
        self.assertEqual(resp.url, detail_url(item))

    def test_legacy_dataset_edit_url_redirects_301(self):
        entity = make_master('d1', kind='catalog_dataset', owner=self.admin)
        item = make_catalog_item(self.catalog, entity)
        resp = self.client.get(reverse('mycatalog_dataset_edit', kwargs={'pk': item.pk}))
        self.assertEqual(resp.status_code, 301)
        self.assertEqual(resp.url, reverse('mycatalog_dataset_detail', kwargs={'pk': item.pk}))

    def test_legacy_curate_url_redirects_301_to_item_page(self):
        item = self.item()
        resp = self.client.get(reverse('catalog_item_curate',
                                       kwargs={'catalog_pk': self.catalog.pk, 'pk': item.pk}))
        self.assertEqual(resp.status_code, 301)
        self.assertEqual(resp.url, detail_url(item))

    def test_legacy_curate_url_for_dataset_goes_to_dataset_page(self):
        entity = make_master('d1', kind='catalog_dataset', owner=self.admin)
        item = make_catalog_item(self.catalog, entity)
        resp = self.client.get(reverse('catalog_item_curate',
                                       kwargs={'catalog_pk': self.catalog.pk, 'pk': item.pk}))
        self.assertEqual(resp.url, reverse('mycatalog_dataset_detail', kwargs={'pk': item.pk}))

    def test_legacy_curate_url_for_second_catalog_redirects_to_that_catalogs_copy(self):
        first = self.item()
        other = make_catalog('Other', admin=self.admin)
        second = make_catalog_item(other, self.master)
        self.assertNotEqual(first.pk, second.pk)
        # Old link: the shared pk (first catalog's row) under the second catalog.
        resp = self.client.get(reverse('catalog_item_curate',
                                       kwargs={'catalog_pk': other.pk, 'pk': first.pk}))
        self.assertEqual(resp.status_code, 301)
        self.assertEqual(resp.url, detail_url(second))

    def test_legacy_curate_url_unknown_pair_404(self):
        item = self.item()
        other = make_catalog('Other', admin=self.admin)
        resp = self.client.get(reverse('catalog_item_curate',
                                       kwargs={'catalog_pk': other.pk, 'pk': item.pk}))
        self.assertEqual(resp.status_code, 404)
