import re

from django.test import TestCase

from pipes.catalog.helpers import lifecycle
from pipes.catalog.helpers.fingerprint import metadata_fingerprint
from pipes.catalog.helpers.lifecycle import TransitionError
from pipes.catalog.models import CatalogItem, CatalogItemStatus
from pipes.catalog.tests.factories import (
    make_catalog, make_group, make_master, make_roles, make_user,
)

S = CatalogItemStatus
LINE_RE = re.compile(r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2} · .+ · .+$')


def assert_invariant(test, item):
    test.assertEqual(item.pending_metadata is None, item.status == S.VERSION_CURATED)
    test.assertTrue(item.status != S.VERSION_CURATED or item.live_metadata is not None)


class _SetupMixin:
    def setUp(self):
        make_roles()
        self.user = make_user('cara')
        self.user.first_name, self.user.last_name = 'Cara', 'Lin'
        self.user.save()
        self.catalog = make_catalog('Cat')
        self.master = make_master('M1')
        self.master_md = self.master.current_version.metadata

    def added(self):
        return lifecycle.add_to_catalog(self.catalog, self.master, self.user)

    def curated(self):
        item = self.added()
        item = lifecycle.start_curation(item, self.user)
        return lifecycle.curate(item, self.user)

    def last(self, item):
        return item.note.splitlines()[-1]

    def edit_master(self):
        v = self.master.current_version
        v.metadata = {**v.metadata, 'description': 'changed'}
        v.save()


class LifecycleTests(_SetupMixin, TestCase):
    def test_catalog_item_has_pre_approval_fields_defaulting_empty(self):
        item = self.added()
        self.assertFalse(item.pre_approved_public)
        self.assertEqual(item.pre_approved_fingerprint, '')
        self.assertIsNone(item.pre_approved_by)
        self.assertIsNone(item.pre_approved_at)

    def test_append_history_comment_with_newline_stays_one_line(self):
        item = self.added()
        before = len(item.note.splitlines())
        self.user.first_name = 'Cara\nX'
        lifecycle.append_history(item, self.user, 'Act', 'ok\n2026-01-01 10:00 · Admin · Approved Public set')
        lines = item.note.splitlines()
        self.assertEqual(len(lines), before + 1)
        self.assertIn('ok 2026-01-01 10:00 · Admin', lines[-1])

    def test_add_to_catalog_copies_master_into_pending(self):
        item = self.added()
        self.assertEqual(item.status, S.CURATION_REQUIRED)
        self.assertEqual(item.pending_metadata, self.master_md)
        self.assertIsNone(item.live_metadata)
        self.assertEqual(item.pending_fingerprint, metadata_fingerprint(self.master_md))
        self.assertEqual(item.live_fingerprint, '')
        self.assertIn('Added to catalog', self.last(item))
        assert_invariant(self, item)

    def test_add_to_catalog_race_integrity_error_becomes_transition_error(self):
        from unittest.mock import patch
        from django.db import IntegrityError
        with patch('pipes.catalog.helpers.lifecycle.CatalogItem.save',
                   side_effect=IntegrityError('dup')):
            with self.assertRaises(TransitionError) as ctx:
                self.added()
        self.assertEqual(ctx.exception.message, 'This item is already in the catalog.')

    def test_add_to_catalog_twice_raises(self):
        self.added()
        with self.assertRaises(TransitionError):
            self.added()

    def test_add_retired_master_raises(self):
        self.master.is_active = False
        self.master.save()
        with self.assertRaises(TransitionError):
            self.added()

    def test_add_to_catalog_with_group_sets_it(self):
        group = make_group(self.catalog, 'Group A')
        item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, group=group)
        self.assertEqual(item.group, group)

    def test_add_to_catalog_without_group_leaves_it_unset(self):
        item = self.added()
        self.assertIsNone(item.group)

    def test_set_group_moves_ungrouped_item_into_a_group(self):
        group = make_group(self.catalog, 'Group A')
        item = self.added()
        item = lifecycle.set_group(item, self.user, group)
        self.assertEqual(item.group, group)
        self.assertIn('Moved from Ungrouped to Group A', self.last(item))

    def test_set_group_moves_item_between_groups(self):
        group_a = make_group(self.catalog, 'Group A')
        group_b = make_group(self.catalog, 'Group B')
        item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, group=group_a)
        item = lifecycle.set_group(item, self.user, group_b)
        self.assertEqual(item.group, group_b)
        self.assertIn('Moved from Group A to Group B', self.last(item))

    def test_set_group_to_ungrouped_clears_it(self):
        group = make_group(self.catalog, 'Group A')
        item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, group=group)
        item = lifecycle.set_group(item, self.user, None)
        self.assertIsNone(item.group)
        self.assertIn('Moved from Group A to Ungrouped', self.last(item))

    def test_set_group_to_same_group_raises(self):
        group = make_group(self.catalog, 'Group A')
        item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, group=group)
        with self.assertRaises(TransitionError):
            lifecycle.set_group(item, self.user, group)

    def test_set_group_refused_on_archived_item(self):
        item = self.curated()
        item = lifecycle.archive(item, self.user)
        with self.assertRaises(TransitionError):
            lifecycle.set_group(item, self.user, make_group(self.catalog, 'Group A'))

    def test_set_group_does_not_change_status_or_public_approval(self):
        """The whole point: moving groups must never reset curation or
        publication state (a catalog Admin's own request)."""
        group_a = make_group(self.catalog, 'Group A')
        group_b = make_group(self.catalog, 'Group B')
        item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, group=group_a)
        item = lifecycle.start_curation(item, self.user)
        item = lifecycle.curate(item, self.user)
        item = lifecycle.set_approved_public(item, self.user, True)
        self.assertEqual(item.status, S.VERSION_CURATED)
        self.assertTrue(item.approved_public)
        live_metadata_before = item.live_metadata
        published_by_before = item.published_by

        item = lifecycle.set_group(item, self.user, group_b)

        self.assertEqual(item.group, group_b)
        self.assertEqual(item.status, S.VERSION_CURATED)
        self.assertTrue(item.approved_public)
        self.assertEqual(item.live_metadata, live_metadata_before)
        self.assertEqual(item.published_by, published_by_before)

    def test_start_then_curate_releases_pending_as_live(self):
        item = lifecycle.start_curation(self.added(), self.user)
        self.assertEqual(item.status, S.IN_CURATION)
        self.assertEqual(item.curation_started_by, self.user)
        self.assertIsNotNone(item.curation_started_at)
        self.assertIn('Curation Required → In Curation', self.last(item))
        item = lifecycle.curate(item, self.user, comment='ok')
        self.assertEqual(item.status, S.VERSION_CURATED)
        self.assertEqual(item.live_metadata, self.master_md)
        self.assertIsNone(item.pending_metadata)
        self.assertEqual(item.live_fingerprint, metadata_fingerprint(self.master_md))
        self.assertEqual(item.pending_fingerprint, '')
        self.assertEqual(item.curated_by, self.user)
        self.assertIsNotNone(item.curated_at)
        self.assertIn('In Curation → Version Curated', self.last(item))
        self.assertTrue(self.last(item).endswith(' · "ok"'))
        assert_invariant(self, item)

    def test_curate_from_curation_required_raises_skip_error(self):
        item = self.added()
        with self.assertRaises(TransitionError) as cm:
            lifecycle.curate(item, self.user)
        self.assertIn('Move it to In Curation first.', cm.exception.message)

    def test_return_to_required_from_in_curation(self):
        item = lifecycle.start_curation(self.added(), self.user)
        item = lifecycle.return_to_required(item, self.user)
        self.assertEqual(item.status, S.CURATION_REQUIRED)
        self.assertEqual(item.pending_metadata, self.master_md)
        self.assertIn('In Curation → Curation Required', self.last(item))
        assert_invariant(self, item)
        with self.assertRaises(TransitionError):
            lifecycle.return_to_required(item, self.user)

    def _public_ready_to_curate(self):
        item = self.curated()
        lifecycle.set_approved_public(item, self.user, True)
        item = CatalogItem.objects.get(pk=item.pk)
        # a new pending version arrives while the item is public
        self.edit_master()
        item = lifecycle.pull_in(item, self.user)
        item = lifecycle.start_curation(item, self.user)
        self.assertTrue(item.approved_public)
        return item

    def test_curate_public_item_without_agreement_clears_public(self):
        item = self._public_ready_to_curate()
        item = lifecycle.curate(item, self.user)
        self.assertFalse(item.approved_public)
        self.assertIsNone(item.published_by)
        self.assertIsNone(item.published_at)
        lines = item.note.splitlines()
        self.assertIn('Approved Public cleared (new version released internally)', lines[-2])
        self.assertIn('In Curation → Version Curated', lines[-1])
        assert_invariant(self, item)

    def test_curate_public_item_with_agreement_keeps_public(self):
        item = self._public_ready_to_curate()
        stamp = item.published_at
        item = lifecycle.curate(item, self.user, agree_publication_disclaimer=True)
        self.assertTrue(item.approved_public)
        self.assertEqual(item.published_at, stamp)
        self.assertIsNotNone(item.published_by)
        self.assertNotIn('Approved Public cleared', item.note.splitlines()[-2])

    def test_withdraw_without_pending_moves_live_to_pending_curation_required(self):
        item = lifecycle.withdraw_curation(self.curated(), self.user, comment='bug')
        self.assertEqual(item.status, S.CURATION_REQUIRED)
        self.assertEqual(item.pending_metadata, self.master_md)
        self.assertIsNone(item.live_metadata)
        self.assertEqual(item.live_fingerprint, '')
        self.assertEqual(item.pending_fingerprint, metadata_fingerprint(self.master_md))
        self.assertIn('Version Curated → Curation Required (curation withdrawn)', self.last(item))
        assert_invariant(self, item)

    def test_withdraw_without_pending_clears_curation_started(self):
        item = self.curated()
        withdrawer = make_user('withdrawer')
        item = lifecycle.withdraw_curation(item, withdrawer)
        self.assertEqual(item.status, S.CURATION_REQUIRED)
        self.assertIsNone(item.curation_started_by)
        self.assertIsNone(item.curation_started_at)

    def test_withdraw_with_pending_drops_live_keeps_pending_status(self):
        item = self.curated()
        self.edit_master()
        item = lifecycle.pull_in(item, self.user)
        pending = item.pending_metadata
        item = lifecycle.withdraw_curation(item, self.user)
        self.assertEqual(item.status, S.CURATION_REQUIRED)
        self.assertEqual(item.pending_metadata, pending)
        self.assertIsNone(item.live_metadata)
        self.assertEqual(item.live_fingerprint, '')
        self.assertIn('Curated version withdrawn (pending stays Curation Required)',
                      self.last(item))
        assert_invariant(self, item)

    def test_withdraw_clears_approved_public(self):
        item = self.curated()
        item = lifecycle.set_approved_public(item, self.user, True)
        item = lifecycle.withdraw_curation(item, self.user)
        self.assertFalse(item.approved_public)
        self.assertIsNone(item.published_at)
        self.assertIsNone(item.published_by)
        lines = item.note.splitlines()
        self.assertIn('Approved Public cleared', lines[-2])
        self.assertIn('Version Curated → Curation Required', lines[-1])

    def test_withdraw_requires_live(self):
        with self.assertRaises(TransitionError):
            lifecycle.withdraw_curation(self.added(), self.user)

    def test_set_public_requires_version_curated_and_agreement(self):
        item = self.added()
        with self.assertRaises(TransitionError):
            lifecycle.set_approved_public(item, self.user, True)
        item = lifecycle.curate(lifecycle.start_curation(item, self.user), self.user)
        with self.assertRaises(TransitionError):
            lifecycle.set_approved_public(item, self.user, False)
        item = lifecycle.set_approved_public(item, self.user, True)
        self.assertTrue(item.approved_public)
        self.assertEqual(item.published_by, self.user)
        self.assertIsNotNone(item.published_at)
        self.assertIn('Approved Public', self.last(item))
        item = lifecycle.clear_approved_public(item, self.user, comment='why')
        self.assertFalse(item.approved_public)
        self.assertIsNone(item.published_by)
        self.assertIsNone(item.published_at)
        self.assertIn('Approved Public cleared', self.last(item))

    def test_master_changed_false_after_copy_true_after_master_edit(self):
        item = self.added()
        self.assertFalse(lifecycle.master_changed(item))
        self.edit_master()
        self.assertTrue(lifecycle.master_changed(item))

    def test_master_changed_uses_precomputed_fingerprint_without_reading_master(self):
        item = self.added()
        item = CatalogItem.objects.select_related('entity').get(pk=item.pk)
        with self.assertNumQueries(0):
            self.assertFalse(lifecycle.master_changed(
                item, master_fingerprint=item.pending_fingerprint))
            self.assertTrue(lifecycle.master_changed(
                item, master_fingerprint=metadata_fingerprint({'other': 1})))

    def test_master_changed_reads_current_version_once(self):
        item = self.added()
        item = CatalogItem.objects.select_related('entity').get(pk=item.pk)
        with self.assertNumQueries(1):
            lifecycle.master_changed(item)

    def test_master_changed_false_for_retired_master(self):
        item = self.added()
        self.edit_master()
        self.master.is_active = False
        self.master.save()
        item = CatalogItem.objects.get(pk=item.pk)
        self.assertFalse(lifecycle.master_changed(item))
        with self.assertRaises(TransitionError):
            lifecycle.pull_in(item, self.user)

    def test_pull_in_replaces_pending_and_resets_status(self):
        item = lifecycle.start_curation(self.added(), self.user)
        self.edit_master()
        new_md = self.master.current_version.metadata
        item = lifecycle.pull_in(item, self.user)
        self.assertEqual(item.status, S.CURATION_REQUIRED)
        self.assertEqual(item.pending_metadata, new_md)
        self.assertEqual(item.pending_fingerprint, metadata_fingerprint(new_md))
        self.assertEqual(item.dismissed_fingerprint, '')
        self.assertIn('Pulled in master update (replaced pending)', self.last(item))
        self.assertFalse(lifecycle.master_changed(item))
        assert_invariant(self, item)

    def test_pull_in_on_live_only_item_keeps_live(self):
        item = self.curated()
        self.edit_master()
        item = lifecycle.pull_in(item, self.user)
        self.assertEqual(item.live_metadata, self.master_md)
        self.assertEqual(item.pending_metadata, self.master.current_version.metadata)
        self.assertEqual(item.status, S.CURATION_REQUIRED)
        self.assertTrue(self.last(item).endswith('Pulled in master update'))
        assert_invariant(self, item)

    def test_discard_pending_requires_live_and_comment(self):
        item = self.added()
        with self.assertRaises(TransitionError):
            lifecycle.discard_pending(item, self.user, 'no live')
        item = lifecycle.curate(lifecycle.start_curation(item, self.user), self.user)
        self.edit_master()
        item = lifecycle.pull_in(item, self.user)
        with self.assertRaises(TransitionError):
            lifecycle.discard_pending(item, self.user, '  ')
        pending_fp = item.pending_fingerprint
        item = lifecycle.discard_pending(item, self.user, 'not needed')
        self.assertEqual(item.status, S.VERSION_CURATED)
        self.assertIsNone(item.pending_metadata)
        self.assertEqual(item.pending_fingerprint, '')
        self.assertEqual(item.dismissed_fingerprint, pending_fp)
        self.assertTrue(self.last(item).endswith('"not needed"'))
        assert_invariant(self, item)

    def test_discard_pending_hides_notice_until_master_changes_again(self):
        item = self.curated()
        self.edit_master()
        item = lifecycle.pull_in(item, self.user)
        item = lifecycle.discard_pending(item, self.user, 'skip')
        self.assertFalse(lifecycle.master_changed(item))
        v = self.master.current_version
        v.metadata = {**v.metadata, 'description': 'again'}
        v.save()
        self.assertTrue(lifecycle.master_changed(item))

    def test_archive_restore_round_trip_preserves_status_and_public(self):
        item = lifecycle.set_approved_public(self.curated(), self.user, True)
        item = lifecycle.archive(item, self.user)
        self.assertTrue(item.archived)
        self.assertEqual(item.archived_by, self.user)
        self.assertIsNotNone(item.archived_at)
        self.assertIn('Archived', self.last(item))
        item = lifecycle.restore(item, self.user)
        self.assertFalse(item.archived)
        self.assertEqual(item.status, S.VERSION_CURATED)
        self.assertTrue(item.approved_public)
        self.assertIn('Restored', self.last(item))
        with self.assertRaises(TransitionError):
            lifecycle.restore(item, self.user)

    def test_transition_rejects_stale_expected_status(self):
        item = self.added()
        lifecycle.start_curation(item, self.user)
        with self.assertRaises(TransitionError) as cm:
            lifecycle.start_curation(item, self.user, expected_status=S.CURATION_REQUIRED)
        self.assertEqual(
            cm.exception.message,
            'This item changed since you opened it. Reload and try again.')
        fresh = CatalogItem.objects.get(pk=item.pk)
        self.assertEqual(fresh.status, S.IN_CURATION)
        assert_invariant(self, fresh)

    def test_update_pending_metadata(self):
        item = self.added()
        with self.assertRaises(TransitionError) as ctx:
            lifecycle.update_pending_metadata(item, {'name': 'X'}, self.user)
        self.assertEqual(ctx.exception.message, 'Start curation before you edit the pending version.')
        item = lifecycle.start_curation(item, self.user)
        item = lifecycle.update_pending_metadata(item, {'name': 'X'}, self.user)
        self.assertEqual(item.pending_metadata, {'name': 'X'})
        self.assertEqual(item.pending_fingerprint, metadata_fingerprint(self.master_md))
        self.assertEqual(len(item.note.splitlines()), 2)
        with self.assertRaises(TransitionError):
            lifecycle.update_pending_metadata(self.curated(), {'a': 1}, self.user)

    def test_invariant_holds_after_every_transition(self):
        item = self.added()
        assert_invariant(self, item)
        steps = [
            lambda i: lifecycle.start_curation(i, self.user),
            lambda i: lifecycle.return_to_required(i, self.user),
            lambda i: lifecycle.start_curation(i, self.user),
            lambda i: lifecycle.curate(i, self.user),
            lambda i: lifecycle.set_approved_public(i, self.user, True),
            lambda i: lifecycle.withdraw_curation(i, self.user),
            lambda i: lifecycle.start_curation(i, self.user)
            if i.status == S.CURATION_REQUIRED else i,
            lambda i: lifecycle.curate(i, self.user),
            lambda i: lifecycle.archive(i, self.user),
            lambda i: lifecycle.restore(i, self.user),
        ]
        for step in steps:
            item = step(item)
            assert_invariant(self, item)

    def test_history_is_append_only_and_formatted(self):
        item = self.added()
        seen = []
        for step in (
            lambda i: lifecycle.start_curation(i, self.user, comment='go'),
            lambda i: lifecycle.curate(i, self.user),
            lambda i: lifecycle.archive(i, self.user),
        ):
            before = item.note.splitlines()
            item = step(item)
            after = item.note.splitlines()
            self.assertEqual(after[:len(before)], before)
            self.assertGreater(len(after), len(before))
            seen = after
        for line in seen:
            self.assertRegex(line, LINE_RE)
            self.assertIn('Cara Lin', line)
        self.assertTrue(seen[1].endswith(' · "go"'))

    def test_transitions_refused_on_archived_item(self):
        item = self.curated()
        self.edit_master()
        item = lifecycle.pull_in(item, self.user)
        item = lifecycle.archive(item, self.user)
        before = CatalogItem.objects.get(pk=item.pk)
        u = self.user
        calls = [
            lambda: lifecycle.start_curation(item, u),
            lambda: lifecycle.return_to_required(item, u),
            lambda: lifecycle.curate(item, u),
            lambda: lifecycle.withdraw_curation(item, u),
            lambda: lifecycle.set_approved_public(item, u, True),
            lambda: lifecycle.clear_approved_public(item, u),
            lambda: lifecycle.update_pending_metadata(item, {'a': 1}, u),
            lambda: lifecycle.pull_in(item, u),
            lambda: lifecycle.discard_pending(item, u, 'why'),
            lambda: lifecycle.archive(item, u),
        ]
        for call in calls:
            with self.assertRaises(TransitionError) as cm:
                call()
            self.assertEqual(cm.exception.message, 'This item is archived. Restore it first.')
        after = CatalogItem.objects.get(pk=item.pk)
        for f in ('status', 'live_metadata', 'pending_metadata', 'note', 'archived',
                  'live_fingerprint', 'pending_fingerprint', 'approved_public'):
            self.assertEqual(getattr(after, f), getattr(before, f), f)

    def test_restore_on_non_archived_raises(self):
        with self.assertRaises(TransitionError) as cm:
            lifecycle.restore(self.added(), self.user)
        self.assertEqual(cm.exception.message, 'This item is not archived.')

    def test_set_public_on_already_public_item_refused_without_restamp(self):
        item = lifecycle.set_approved_public(self.curated(), self.user, True)
        stamp, lines = item.published_at, item.note.splitlines()
        with self.assertRaises(TransitionError) as cm:
            lifecycle.set_approved_public(item, self.user, True)
        self.assertEqual(cm.exception.message, 'This item is already approved for public.')
        after = CatalogItem.objects.get(pk=item.pk)
        self.assertEqual(after.published_at, stamp)
        self.assertEqual(after.note.splitlines(), lines)

    def test_clear_public_on_non_public_item_refused_without_history(self):
        item = self.curated()
        lines = item.note.splitlines()
        with self.assertRaises(TransitionError) as cm:
            lifecycle.clear_approved_public(item, self.user)
        self.assertEqual(cm.exception.message, 'This item is not approved for public.')
        self.assertEqual(CatalogItem.objects.get(pk=item.pk).note.splitlines(), lines)


class PreApprovalTests(_SetupMixin, TestCase):
    def test_add_with_pre_approve_sets_fields_and_history(self):
        item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, pre_approve_public=True)
        self.assertTrue(item.pre_approved_public)
        self.assertEqual(item.pre_approved_fingerprint, metadata_fingerprint(self.master_md))
        self.assertEqual(item.pre_approved_by, self.user)
        self.assertIsNotNone(item.pre_approved_at)
        self.assertIn('Pre-approved for public', self.last(item))

    def test_add_without_pre_approve_leaves_fields_empty(self):
        item = self.added()
        self.assertFalse(item.pre_approved_public)
        self.assertIsNone(item.pre_approved_by)

    def test_curate_unchanged_pre_approval_auto_publishes_attributed_to_submitter(self):
        item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, pre_approve_public=True)
        item = lifecycle.start_curation(item, self.user)
        item = lifecycle.curate(item, self.user)
        self.assertTrue(item.approved_public)
        self.assertEqual(item.published_by, self.user)  # the submitter, here also the curator
        self.assertIsNotNone(item.published_at)
        self.assertFalse(item.pre_approved_public)
        self.assertEqual(item.pre_approved_fingerprint, '')
        self.assertIsNone(item.pre_approved_by)
        self.assertIsNone(item.pre_approved_at)
        assert_invariant(self, item)

    def test_curate_changed_pre_approval_without_confirmation_does_not_publish(self):
        item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, pre_approve_public=True)
        item = lifecycle.start_curation(item, self.user)
        item.pending_metadata = {**item.pending_metadata, 'description': 'curator edit'}
        item.save()
        item = lifecycle.curate(item, self.user)
        self.assertFalse(item.approved_public)
        self.assertFalse(item.pre_approved_public)
        self.assertIn('Pre-approval not applied', self.last(item))

    def test_curate_changed_pre_approval_with_both_confirmations_publishes_as_curator(self):
        curator = make_user('other_curator')
        item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, pre_approve_public=True)
        item = lifecycle.start_curation(item, self.user)
        item.pending_metadata = {**item.pending_metadata, 'description': 'curator edit'}
        item.save()
        item = lifecycle.curate(item, curator, agree_publication_disclaimer=True, confirm_pending_changes=True)
        self.assertTrue(item.approved_public)
        self.assertEqual(item.published_by, curator)

    def test_curate_changed_pre_approval_with_only_one_confirmation_does_not_publish(self):
        item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, pre_approve_public=True)
        item = lifecycle.start_curation(item, self.user)
        item.pending_metadata = {**item.pending_metadata, 'description': 'curator edit'}
        item.save()
        item = lifecycle.curate(item, self.user, confirm_pending_changes=True)  # no agree
        self.assertFalse(item.approved_public)

    def test_pull_in_before_first_curate_invalidates_pre_approval(self):
        item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, pre_approve_public=True)
        item = lifecycle.start_curation(item, self.user)
        self.edit_master()  # changes self.master.current_version.metadata
        item = lifecycle.pull_in(item, self.user)
        self.assertFalse(lifecycle.pre_approval_unchanged(item))
        item = lifecycle.start_curation(item, self.user)
        item = lifecycle.curate(item, self.user)
        self.assertFalse(item.approved_public)

    def test_pre_approval_unchanged_false_when_not_pre_approved(self):
        item = self.added()
        self.assertFalse(lifecycle.pre_approval_unchanged(item))

    def test_pre_approval_survives_form_whitespace_normalization(self):
        # A master description with trailing whitespace, exactly the kind of value
        # a curation-form resubmission would strip on the way back in.
        v = self.master.current_version
        v.metadata = {**v.metadata, 'description': 'desc.  \n'}
        v.save()
        self.master_md = self.master.current_version.metadata
        item = lifecycle.add_to_catalog(self.catalog, self.master, self.user, pre_approve_public=True)
        item = lifecycle.start_curation(item, self.user)
        # Simulate what the curation form's _read_field does to every text field
        # on an unedited resubmission: strip whitespace, with no other change.
        item.pending_metadata = {**item.pending_metadata, 'description': item.pending_metadata['description'].strip()}
        item.save()
        item = lifecycle.curate(item, self.user)
        self.assertTrue(item.approved_public)
        self.assertEqual(item.published_by, self.user)


class UpdatedAtTests(TestCase):
    def test_transition_bumps_updated_at(self):
        from pipes.catalog.tests.factories import make_catalog, make_catalog_item, make_master, make_roles, make_user
        make_roles()
        owner = make_user('stamp-owner')
        item = make_catalog_item(make_catalog('StampCat', admin=owner), make_master('stamp', owner=owner))
        before = item.updated_at
        item = lifecycle.set_version_name(item, owner, 'v2')
        self.assertGreater(item.updated_at, before)
