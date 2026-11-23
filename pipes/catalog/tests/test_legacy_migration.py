"""Tests for the shared-item split data migration (ADR 0029 §13).

These run against HISTORICAL models at catalog 0011, where the old structures
(`Catalog.items`, `CatalogGroup.items`, `CatalogCurationItem`,
`CatalogItem.entity_version`) still exist, so they keep working after later
migrations remove those structures from the live models.
"""
import re
from datetime import timedelta
from io import StringIO

from django.core.management import CommandError, call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone

from pipes.catalog.helpers.fingerprint import metadata_fingerprint
from pipes.catalog.helpers.legacy_migration import (
    MigrationReport, migrate_shared_items, reverse_shared_items,
)

STATE_0011 = ('catalog', '0011_catalogitem_per_catalog_fields')
STATE_0012 = ('catalog', '0012_split_shared_catalog_items')
MIGRATED_RE = re.compile(
    r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2} · system · Migrated from shared catalog item #(\d+)$'
)


class LegacyMigrationTestBase(TransactionTestCase):
    def setUp(self):
        # Registered first so a later setUp failure can't leave the test DB at 0011.
        self.addCleanup(self.migrate_to_latest)
        executor = MigrationExecutor(connection)
        executor.migrate([STATE_0011])
        executor.loader.build_graph()
        self.use_apps(executor.loader.project_state(STATE_0011).apps)

    @staticmethod
    def migrate_to_latest():
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def use_apps(self, apps):
        self.apps = apps
        self.User = apps.get_model('auth', 'User')
        self.Entity = apps.get_model('domain', 'Entity')
        self.EntityVersion = apps.get_model('domain', 'EntityVersion')
        self.Catalog = apps.get_model('catalog', 'Catalog')
        self.CatalogGroup = apps.get_model('catalog', 'CatalogGroup')
        self.CatalogItem = apps.get_model('catalog', 'CatalogItem')
        self.CatalogCurationItem = apps.get_model('catalog', 'CatalogCurationItem')

    # -- fixtures built with the old (0011) structures -------------------------

    def user(self, username):
        return self.User.objects.create(username=username, email=f'{username}@example.com')

    def master(self, name, metadata=None):
        entity = self.Entity.objects.create(family='default', kind='catalog_model', name=name)
        self.EntityVersion.objects.create(
            entity=entity, version=1, is_current=True,
            metadata={'name': name} if metadata is None else metadata,
        )
        return entity

    def item(self, entity, note='', created_at=None, created_by=None, **extra):
        version = self.EntityVersion.objects.filter(entity=entity, is_current=True).first()
        item = self.CatalogItem.objects.create(
            entity=entity, entity_version=version, note=note, created_by=created_by, **extra,
        )
        if created_at is not None:
            self.CatalogItem.objects.filter(pk=item.pk).update(created_at=created_at)
            item.refresh_from_db()
        return item

    def catalog(self, name):
        return self.Catalog.objects.create(name=name)

    def link(self, catalog, item, status='uncurated', note='', curated_by=None, curated_at=None):
        """Old-style membership. status=None means no CatalogCurationItem row."""
        catalog.items.add(item)
        if status is not None:
            self.CatalogCurationItem.objects.create(
                catalog=catalog, item=item, status=status, note=note,
                curated_by=curated_by, curated_at=curated_at,
            )

    def group(self, catalog, name, order=0, items=()):
        group = self.CatalogGroup.objects.create(catalog=catalog, name=name, order=order)
        for item in items:
            group.items.add(item)
        return group

    def run_migration(self):
        report = MigrationReport()
        migrate_shared_items(self.apps, report)
        return report

    def rows_for(self, entity):
        return list(self.CatalogItem.objects.filter(entity_id=entity.pk).order_by('catalog_id'))

    def assert_invariant(self, row):
        self.assertEqual(row.pending_metadata is None, row.status == 'version_curated')
        self.assertTrue(row.status != 'version_curated' or row.live_metadata is not None)


class MigrateSharedItemsTests(LegacyMigrationTestBase):
    def test_single_catalog_item_keeps_pk_and_maps_status(self):
        expected = {
            'uncurated': ('curation_required', 'pending'),
            'in_curation': ('in_curation', 'pending'),
            'curated': ('version_curated', 'live'),
        }
        items = {}
        for old_status in expected:
            entity = self.master(f'M-{old_status}', metadata={'name': old_status, 'n': 1})
            item = self.item(entity)
            self.link(self.catalog(f'C-{old_status}'), item, status=old_status)
            items[old_status] = item

        self.run_migration()

        for old_status, (new_status, slot) in expected.items():
            old = items[old_status]
            row = self.CatalogItem.objects.get(pk=old.pk)
            md = {'name': old_status, 'n': 1}
            self.assertEqual(row.status, new_status)
            self.assertEqual(row.catalog.name, f'C-{old_status}')
            if slot == 'live':
                self.assertEqual(row.live_metadata, md)
                self.assertEqual(row.live_fingerprint, metadata_fingerprint(md))
                self.assertIsNone(row.pending_metadata)
                self.assertEqual(row.pending_fingerprint, '')
            else:
                self.assertEqual(row.pending_metadata, md)
                self.assertEqual(row.pending_fingerprint, metadata_fingerprint(md))
                self.assertIsNone(row.live_metadata)
                self.assertEqual(row.live_fingerprint, '')
            self.assert_invariant(row)
            self.assertEqual(self.rows_for(old.entity), [row])

    def test_multi_catalog_item_splits_into_one_row_per_catalog_with_own_status(self):
        curator = self.user('cara')
        adder = self.user('adam')
        curated_at = timezone.now() - timedelta(days=3)
        created_at = timezone.now() - timedelta(days=30)
        entity = self.master('M')
        item = self.item(entity, created_by=adder, created_at=created_at)
        c1, c2, c3 = self.catalog('C1'), self.catalog('C2'), self.catalog('C3')
        self.link(c1, item, 'curated', curated_by=curator, curated_at=curated_at)
        self.link(c2, item, 'in_curation')
        self.link(c3, item, 'uncurated')

        report = self.run_migration()

        rows = self.rows_for(entity)
        self.assertEqual([r.catalog_id for r in rows], [c1.pk, c2.pk, c3.pk])
        self.assertEqual(rows[0].pk, item.pk)
        self.assertEqual(
            [r.status for r in rows], ['version_curated', 'in_curation', 'curation_required'])
        self.assertEqual(rows[0].curated_by_id, curator.pk)
        self.assertEqual(rows[0].curated_at, curated_at)
        for row in rows:
            self.assertEqual(row.entity_version_id, item.entity_version_id)
            self.assertEqual(row.created_by_id, adder.pk)
            self.assertEqual(row.created_at, created_at)
            self.assert_invariant(row)
        self.assertEqual(report.rows_created, 2)
        self.assertEqual(report.rows_per_catalog, {c1.pk: 1, c2.pk: 1, c3.pk: 1})

    def test_orphan_item_row_deleted_entity_kept(self):
        entity = self.master('Orphan')
        item = self.item(entity)

        report = self.run_migration()

        self.assertFalse(self.CatalogItem.objects.filter(pk=item.pk).exists())
        self.assertTrue(self.Entity.objects.filter(pk=entity.pk).exists())
        self.assertTrue(self.EntityVersion.objects.filter(entity=entity).exists())
        self.assertEqual(report.orphans_dropped, 1)
        self.assertEqual(report.orphan_item_pks, [item.pk])

    def test_approved_public_copied_only_to_curated_rows(self):
        publisher = self.user('pat')
        published_at = timezone.now() - timedelta(days=1)
        entity = self.master('M')
        item = self.item(entity, approved_public=True, published_by=publisher,
                         published_at=published_at)
        c1, c2 = self.catalog('C1'), self.catalog('C2')
        self.link(c1, item, 'uncurated')
        self.link(c2, item, 'curated')

        report = self.run_migration()

        uncurated_row, curated_row = self.rows_for(entity)
        self.assertTrue(curated_row.approved_public)
        self.assertEqual(curated_row.published_by_id, publisher.pk)
        self.assertEqual(curated_row.published_at, published_at)
        self.assertFalse(uncurated_row.approved_public)
        self.assertIsNone(uncurated_row.published_by_id)
        self.assertIsNone(uncurated_row.published_at)
        self.assertEqual(report.public_without_curated, [])

    def test_public_without_any_curated_catalog_is_reported_and_cleared(self):
        publisher = self.user('pat')
        entity = self.master('M')
        item = self.item(entity, approved_public=True, published_by=publisher,
                         published_at=timezone.now())
        self.link(self.catalog('C1'), item, 'in_curation')
        self.link(self.catalog('C2'), item, 'uncurated')

        report = self.run_migration()

        self.assertEqual(report.public_without_curated, [item.pk])
        for row in self.rows_for(entity):
            self.assertFalse(row.approved_public)
            self.assertIsNone(row.published_by_id)
            self.assertIsNone(row.published_at)
            # The cleared approval is kept in the history so it isn't lost.
            self.assertIn(
                f'Approved Public cleared: no catalog had this item as Curated '
                f'(published by user #{publisher.pk}', row.note)
        self.assertTrue(any('Approved Public with no curated catalog' in line
                            for line in report.lines()))

    def test_missing_curation_row_treated_as_uncurated(self):
        entity = self.master('M')
        item = self.item(entity)
        self.link(self.catalog('C1'), item, status=None)

        report = self.run_migration()

        row = self.CatalogItem.objects.get(pk=item.pk)
        self.assertEqual(row.status, 'curation_required')
        self.assertEqual(row.pending_metadata, {'name': 'M'})
        self.assertIsNone(row.curated_by_id)
        self.assertEqual(report.status_before['uncurated'], 1)
        self.assertEqual(report.status_after['curation_required'], 1)

    def test_first_group_by_order_kept_and_multi_group_reported(self):
        entity = self.master('M')
        item = self.item(entity)
        catalog = self.catalog('C1')
        self.link(catalog, item, 'curated')
        self.group(catalog, 'Zeta', order=2, items=[item])
        b = self.group(catalog, 'Beta', order=1, items=[item])
        a = self.group(catalog, 'Alpha', order=1, items=[item])

        report = self.run_migration()

        row = self.CatalogItem.objects.get(pk=item.pk)
        self.assertEqual(row.group_id, a.pk)
        self.assertEqual(len(report.multi_group_items), 1)
        item_pk, catalog_pk, group_pks = report.multi_group_items[0]
        self.assertEqual((item_pk, catalog_pk), (item.pk, catalog.pk))
        self.assertEqual(group_pks[:2], [a.pk, b.pk])
        self.assertEqual(len(group_pks), 3)

    def test_group_from_other_catalog_ignored_and_reported(self):
        entity = self.master('M')
        item = self.item(entity)
        c1, other = self.catalog('C1'), self.catalog('Other')
        self.link(c1, item, 'curated')
        foreign = self.group(other, 'Foreign', items=[item])

        report = self.run_migration()

        row = self.CatalogItem.objects.get(pk=item.pk)
        self.assertEqual(row.catalog_id, c1.pk)
        self.assertIsNone(row.group_id)
        self.assertEqual(report.cross_catalog_groups, [(item.pk, foreign.pk)])

    def test_group_follows_each_catalog_row(self):
        entity = self.master('M')
        item = self.item(entity)
        c1, c2 = self.catalog('C1'), self.catalog('C2')
        self.link(c1, item, 'curated')
        self.link(c2, item, 'uncurated')
        g2 = self.group(c2, 'G2', items=[item])

        report = self.run_migration()

        row1, row2 = self.rows_for(entity)
        self.assertIsNone(row1.group_id)
        self.assertEqual(row2.group_id, g2.pk)
        self.assertEqual(report.cross_catalog_groups, [])

    def test_duplicate_catalog_entity_pair_keeps_newest_and_merges_notes(self):
        entity = self.master('M')
        old = self.item(entity, note='old item note',
                        created_at=timezone.now() - timedelta(days=10))
        new = self.item(entity, note='new item note',
                        created_at=timezone.now() - timedelta(days=1))
        catalog, elsewhere = self.catalog('C1'), self.catalog('C2')
        self.link(catalog, old, 'curated', note='old curation note')
        self.link(catalog, new, 'uncurated')
        self.link(elsewhere, old, 'in_curation')

        report = self.run_migration()

        self.assertEqual(report.duplicate_pairs, [(catalog.pk, entity.pk, [old.pk, new.pk])])
        kept = self.CatalogItem.objects.get(catalog=catalog, entity=entity)
        self.assertEqual(kept.pk, new.pk)
        self.assertEqual(kept.status, 'curation_required')
        self.assertIn('new item note', kept.note)
        self.assertIn('old item note', kept.note)
        self.assertIn('old curation note', kept.note)
        self.assertIn(f'Merged duplicate shared catalog item #{old.pk}', kept.note)
        # The older item keeps its pk for the catalog it still uniquely belongs to.
        self.assertEqual(self.CatalogItem.objects.get(pk=old.pk).catalog_id, elsewhere.pk)
        self.assertEqual(self.CatalogItem.objects.filter(entity=entity).count(), 2)

    def test_duplicate_loser_with_no_other_catalog_is_dropped(self):
        entity = self.master('M')
        old = self.item(entity, note='keep me', created_at=timezone.now() - timedelta(days=5))
        new = self.item(entity, created_at=timezone.now())
        catalog = self.catalog('C1')
        self.link(catalog, old, 'curated')
        self.link(catalog, new, 'curated')

        report = self.run_migration()

        self.assertFalse(self.CatalogItem.objects.filter(pk=old.pk).exists())
        kept = self.CatalogItem.objects.get(pk=new.pk)
        self.assertIn('keep me', kept.note)
        self.assertEqual(report.orphans_dropped, 1)
        self.assertEqual(report.items_after,
                         report.items_before - report.orphans_dropped + report.rows_created)

    def test_empty_metadata_does_not_error(self):
        empty = self.master('Empty', metadata={})
        none_entity = self.Entity.objects.create(family='default', kind='catalog_model',
                                                 name='NoVersion')
        item_empty = self.item(empty)
        item_no_version = self.CatalogItem.objects.create(entity=none_entity, entity_version=None)
        c = self.catalog('C1')
        self.link(c, item_empty, 'curated')
        self.link(c, item_no_version, 'uncurated')

        self.run_migration()

        row = self.CatalogItem.objects.get(pk=item_empty.pk)
        self.assertEqual(row.live_metadata, {})
        self.assertEqual(row.live_fingerprint, metadata_fingerprint({}))
        row = self.CatalogItem.objects.get(pk=item_no_version.pk)
        self.assertEqual(row.pending_metadata, {})
        self.assertEqual(row.pending_fingerprint, metadata_fingerprint({}))

    def test_missing_entity_version_falls_back_to_current_version(self):
        entity = self.master('M', metadata={'name': 'current'})
        item = self.CatalogItem.objects.create(entity=entity, entity_version=None)
        self.link(self.catalog('C1'), item, 'curated')

        self.run_migration()

        self.assertEqual(self.CatalogItem.objects.get(pk=item.pk).live_metadata,
                         {'name': 'current'})

    def test_unknown_old_status_maps_to_curation_required_and_is_counted(self):
        entity = self.master('M')
        item = self.item(entity)
        self.link(self.catalog('C1'), item, 'submitted')

        report = self.run_migration()

        self.assertEqual(self.CatalogItem.objects.get(pk=item.pk).status, 'curation_required')
        self.assertEqual(report.status_before['submitted'], 1)

    def test_note_combines_item_and_curation_notes_plus_migration_line(self):
        entity = self.master('M')
        item = self.item(entity, note='item note')
        bare = self.item(self.master('Bare'))
        c1, c2 = self.catalog('C1'), self.catalog('C2')
        self.link(c1, item, 'curated', note='curation note one')
        self.link(c2, item, 'uncurated', note='')
        self.link(c1, bare, 'uncurated')

        self.run_migration()

        row1, row2 = self.rows_for(entity)
        lines1 = row1.note.split('\n')
        self.assertEqual(lines1[:2], ['item note', 'curation note one'])
        self.assertEqual(len(lines1), 3)
        self.assertEqual(MIGRATED_RE.match(lines1[2]).group(1), str(item.pk))
        lines2 = row2.note.split('\n')
        self.assertEqual(lines2[0], 'item note')
        self.assertEqual(len(lines2), 2)
        self.assertEqual(MIGRATED_RE.match(lines2[1]).group(1), str(item.pk))
        bare_row = self.CatalogItem.objects.get(pk=bare.pk)
        self.assertEqual(MIGRATED_RE.match(bare_row.note).group(1), str(bare.pk))

    def test_curation_note_substring_of_item_note_is_kept_on_first_run(self):
        entity = self.master('M')
        item = self.item(entity, note='Approved by board; update pending')
        self.link(self.catalog('C1'), item, 'curated', note='Approved')

        self.run_migration()

        lines = self.CatalogItem.objects.get(pk=item.pk).note.split('\n')
        self.assertEqual(lines[:2], ['Approved by board; update pending', 'Approved'])
        self.assertEqual(MIGRATED_RE.match(lines[2]).group(1), str(item.pk))

    def test_report_counts_match(self):
        a = self.item(self.master('A'))
        b = self.item(self.master('B'))
        self.item(self.master('Orphan'))
        c1, c2, c3 = self.catalog('C1'), self.catalog('C2'), self.catalog('C3')
        for c in (c1, c2, c3):
            self.link(c, a, 'curated')
        self.link(c1, b, 'in_curation')

        report = self.run_migration()

        self.assertEqual(report.items_before, 3)
        self.assertEqual(report.rows_created, 2)
        self.assertEqual(report.orphans_dropped, 1)
        self.assertEqual(report.items_after, self.CatalogItem.objects.count())
        self.assertEqual(report.items_after,
                         report.items_before - report.orphans_dropped + report.rows_created)
        self.assertEqual(report.status_before, {'curated': 3, 'in_curation': 1})
        self.assertEqual(report.status_after, {'version_curated': 3, 'in_curation': 1})
        self.assertFalse(self.CatalogItem.objects.filter(catalog__isnull=True).exists())
        text = '\n'.join(report.lines())
        self.assertIn('Catalog items before: 3', text)
        self.assertIn('Catalog items after: 4', text)

    def test_stale_curation_rows_are_reported(self):
        """A CatalogCurationItem whose item left that catalog is dropped by 0013; list it."""
        cara = self.user('cara')
        entity = self.master('M')
        item = self.item(entity)
        c1, c2, c3 = self.catalog('C1'), self.catalog('C2'), self.catalog('C3')
        self.link(c1, item, 'curated')
        # Removing an item from a catalog never deleted its curation row.
        self.CatalogCurationItem.objects.create(
            catalog=c2, item=item, status='curated', note='old note', curated_by=cara)
        self.CatalogCurationItem.objects.create(catalog=c3, item=item, status='in_curation')
        orphan = self.item(self.master('Orphan'))
        self.CatalogCurationItem.objects.create(catalog=c1, item=orphan, status='uncurated')

        report = self.run_migration()

        self.assertEqual(report.stale_curation_rows, [
            (c1.pk, orphan.pk, 'uncurated', False, None),
            (c2.pk, item.pk, 'curated', True, cara.pk),
            (c3.pk, item.pk, 'in_curation', False, None),
        ])
        # Stale rows never affect the per-catalog mapping.
        self.assertEqual([r.catalog_id for r in self.rows_for(entity)], [c1.pk])
        self.assertEqual(report.status_before, {'curated': 1})
        text = '\n'.join(report.lines())
        self.assertIn('Curation rows for an item no longer in that catalog '
                      '(deleted by the migration): 3', text)
        self.assertIn(f'  catalog #{c2.pk}, item #{item.pk}: curated, has a note, '
                      f'curated by user #{cara.pk}', text)
        self.assertIn(f'  catalog #{c3.pk}, item #{item.pk}: in_curation, no note, '
                      f'curated by nobody', text)

    def test_duplicate_loser_group_membership_is_reported(self):
        entity = self.master('M')
        old = self.item(entity, created_at=timezone.now() - timedelta(days=5))
        new = self.item(entity, created_at=timezone.now())
        catalog = self.catalog('C1')
        self.link(catalog, old, 'curated')
        self.link(catalog, new, 'uncurated')
        group = self.group(catalog, 'G', items=[old])
        self.group(self.catalog('Other'), 'Foreign', items=[old])

        report = self.run_migration()

        self.assertIsNone(self.CatalogItem.objects.get(pk=new.pk).group_id)
        self.assertEqual(report.duplicate_loser_groups, [(catalog.pk, old.pk, [group.pk], new.pk)])
        text = '\n'.join(report.lines())
        self.assertIn('Group memberships lost by dropped duplicates: 1', text)
        self.assertIn(f'  item #{old.pk} in catalog #{catalog.pk} (kept item #{new.pk}): '
                      f'groups [{group.pk}]', text)

    def test_duplicate_without_group_reports_no_lost_membership(self):
        entity = self.master('M')
        old = self.item(entity, created_at=timezone.now() - timedelta(days=5))
        new = self.item(entity, created_at=timezone.now())
        catalog = self.catalog('C1')
        self.link(catalog, old, 'curated')
        self.link(catalog, new, 'uncurated')
        self.group(catalog, 'G', items=[new])

        report = self.run_migration()

        self.assertEqual(report.duplicate_loser_groups, [])

    def test_duplicate_pair_line_shows_each_items_status_and_public_flag(self):
        entity = self.master('M')
        old = self.item(entity, approved_public=True,
                        created_at=timezone.now() - timedelta(days=5))
        new = self.item(entity, created_at=timezone.now())
        catalog = self.catalog('C1')
        self.link(catalog, old, 'curated')
        self.link(catalog, new, status=None)

        report = self.run_migration()

        text = '\n'.join(report.lines())
        self.assertIn(
            f'  catalog #{catalog.pk}, entity #{entity.pk}: '
            f'item #{old.pk} curated, Approved Public; '
            f'item #{new.pk} uncurated, not public (kept)', text)

    def test_orphan_with_note_is_flagged(self):
        noted = self.item(self.master('Noted'), note='only copy of this note')
        bare = self.item(self.master('Bare'))
        entity = self.master('Dup')
        loser = self.item(entity, note='merged', created_at=timezone.now() - timedelta(days=5))
        winner = self.item(entity, created_at=timezone.now())
        catalog = self.catalog('C1')
        self.link(catalog, loser, 'curated')
        self.link(catalog, winner, 'curated')

        report = self.run_migration()

        self.assertEqual(report.orphans_with_notes, [noted.pk])
        lines = report.lines()
        self.assertIn(f'  item #{noted.pk} (has a note)', lines)
        self.assertIn(f'  item #{bare.pk}', lines)
        self.assertIn(f'  item #{loser.pk} (duplicate; note merged into item #{winner.pk})',
                      lines)

    def test_second_run_does_not_split_again(self):
        """The reused row stays linked to every old catalog; a second run must not
        split it again (0013's unique (catalog, entity) would then fail)."""
        entity = self.master('M')
        item = self.item(entity, note='n')
        c1, c2, c3 = self.catalog('C1'), self.catalog('C2'), self.catalog('C3')
        self.link(c1, item, 'curated')
        self.link(c2, item, 'in_curation')
        self.link(c3, item, 'uncurated')
        self.run_migration()
        first = [(r.pk, r.catalog_id, r.status) for r in self.rows_for(entity)]

        report = self.run_migration()

        self.assertEqual([(r.pk, r.catalog_id, r.status) for r in self.rows_for(entity)], first)
        self.assertEqual(report.rows_created, 0)
        self.assertEqual(report.stale_curation_rows, [])

    def test_already_migrated_row_without_old_link_is_kept(self):
        entity = self.master('M')
        catalog = self.catalog('C1')
        row = self.CatalogItem.objects.create(entity=entity, catalog=catalog,
                                              status='curation_required',
                                              pending_metadata={'name': 'M'})

        report = self.run_migration()

        self.assertTrue(self.CatalogItem.objects.filter(pk=row.pk).exists())
        self.assertEqual(report.orphans_dropped, 0)


class MigrationRoundTripTests(LegacyMigrationTestBase):
    """Run the real 0012 migration forward and back over dirty legacy rows."""

    def build_dirty_data(self):
        publisher = self.user('pat')
        entity = self.master('Shared')
        shared = self.item(entity, note='shared note', approved_public=True,
                           published_by=publisher, published_at=timezone.now())
        c1, c2 = self.catalog('C1'), self.catalog('C2')
        self.link(c1, shared, 'curated', curated_by=None)
        self.link(c2, shared, status=None)
        g2 = self.group(c2, 'G2', items=[shared])
        self.group(self.catalog('Elsewhere'), 'Foreign', items=[shared])
        self.item(self.master('Orphan', metadata={}))
        return entity, c1, c2, g2

    def test_forward_then_reverse(self):
        entity, c1, c2, g2 = self.build_dirty_data()

        executor = MigrationExecutor(connection)
        executor.migrate([STATE_0012])
        executor.loader.build_graph()
        self.use_apps(executor.loader.project_state(STATE_0012).apps)
        rows = self.rows_for(entity)
        self.assertEqual([r.catalog_id for r in rows], [c1.pk, c2.pk])
        self.assertEqual(rows[1].group_id, g2.pk)
        self.assertFalse(self.CatalogItem.objects.filter(catalog__isnull=True).exists())

        executor.migrate([STATE_0011])
        executor.loader.build_graph()
        self.use_apps(executor.loader.project_state(STATE_0011).apps)
        row1, row2 = self.rows_for(entity)
        self.assertEqual(list(self.Catalog.objects.get(pk=c1.pk).items.all()), [row1])
        self.assertEqual(list(self.Catalog.objects.get(pk=c2.pk).items.all()), [row2])
        self.assertEqual(
            self.CatalogCurationItem.objects.get(catalog_id=c1.pk, item=row1).status, 'curated')
        self.assertEqual(
            self.CatalogCurationItem.objects.get(catalog_id=c2.pk, item=row2).status, 'uncurated')
        self.assertEqual(list(self.CatalogGroup.objects.get(pk=g2.pk).items.all()), [row2])

    def test_forward_again_after_reverse_does_not_repeat_curation_note(self):
        entity = self.master('M')
        item = self.item(entity, note='item note')
        self.link(self.catalog('C1'), item, 'curated', note='curation note\nsecond line')

        self.run_migration()
        reverse_shared_items(self.apps, None)
        self.run_migration()

        lines = self.CatalogItem.objects.get(pk=item.pk).note.split('\n')
        self.assertEqual(lines.count('item note'), 1)
        self.assertEqual(lines.count('curation note'), 1)
        self.assertEqual(lines.count('second line'), 1)
        self.assertEqual(len([ln for ln in lines if MIGRATED_RE.match(ln)]), 2)

    def test_forward_again_after_reverse_appends_a_new_curation_note(self):
        entity = self.master('M')
        item = self.item(entity, note='item note')
        catalog = self.catalog('C1')
        self.link(catalog, item, 'curated', note='first')

        self.run_migration()
        reverse_shared_items(self.apps, None)
        self.CatalogCurationItem.objects.filter(catalog=catalog, item=item).update(
            note='first\nadded while rolled back')
        self.run_migration()

        lines = self.CatalogItem.objects.get(pk=item.pk).note.split('\n')
        self.assertEqual(lines.count('first'), 1)
        self.assertEqual(lines.count('added while rolled back'), 1)

    def test_reverse_handles_new_style_rows(self):
        """Rows the new code writes (archived, pending-only, no entity_version) reverse cleanly."""
        entity = self.master('New')
        catalog = self.catalog('C1')
        group = self.group(catalog, 'G')
        row = self.CatalogItem.objects.create(
            entity=entity, catalog=catalog, group=group, entity_version=None,
            status='in_curation', pending_metadata={'name': 'New'},
            live_metadata={'name': 'Old'}, archived=True,
        )

        reverse_shared_items(self.apps, None)

        self.assertEqual(list(catalog.items.all()), [row])
        self.assertEqual(
            self.CatalogCurationItem.objects.get(catalog=catalog, item=row).status, 'in_curation')
        self.assertEqual(list(group.items.all()), [row])
        row.refresh_from_db()
        self.assertEqual(row.entity_version.entity_id, entity.pk)


class DryRunCommandTests(LegacyMigrationTestBase):
    def test_dry_run_command_writes_nothing(self):
        entity = self.master('M')
        item = self.item(entity, note='n')
        self.link(self.catalog('C1'), item, 'curated')
        self.link(self.catalog('C2'), item, 'uncurated')
        self.item(self.master('Orphan'))
        before = (self.CatalogItem.objects.count(),
                  self.CatalogCurationItem.objects.count(),
                  list(self.CatalogItem.objects.values_list('pk', 'note', 'status')))

        out = StringIO()
        call_command('catalog_migration_report', stdout=out)

        after = (self.CatalogItem.objects.count(),
                 self.CatalogCurationItem.objects.count(),
                 list(self.CatalogItem.objects.values_list('pk', 'note', 'status')))
        self.assertEqual(before, after)
        self.assertEqual(self.CatalogItem.objects.filter(catalog__isnull=False).count(), 0)
        text = out.getvalue()
        self.assertIn('Catalog items before: 2', text)
        self.assertIn('Catalog items after: 2', text)
        self.assertIn('Dry run: no changes were written.', text)

    def test_command_refuses_when_not_at_0011(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

        with self.assertRaisesMessage(
                CommandError,
                'Apply migrations up to catalog 0011 first: manage.py migrate catalog 0011'):
            call_command('catalog_migration_report', stdout=StringIO())


STATE_0013 = ('catalog', '0013_remove_shared_catalog_structures')


class Migration0013GuardTests(LegacyMigrationTestBase):
    """0013 deletes only catalog-NULL rows with no Catalog.items link, and
    refuses (deleting nothing) when a catalog-NULL row still has one."""

    def setUp(self):
        super().setUp()
        executor = MigrationExecutor(connection)
        executor.migrate([STATE_0012])
        executor.loader.build_graph()
        self.use_apps(executor.loader.project_state(STATE_0012).apps)

    def migrate_to_0013(self):
        executor = MigrationExecutor(connection)
        executor.migrate([STATE_0013])

    def test_linked_catalog_null_row_raises_and_deletes_nothing(self):
        # A pre-0029 writer added this row to a catalog after 0012 ran.
        linked = self.item(self.master('Linked'))
        self.catalog('C1').items.add(linked)
        unlinked = self.item(self.master('Unlinked'))

        with self.assertRaisesMessage(
                RuntimeError,
                'catalog 0013: 1 catalog items still have catalog links but no catalog; '
                'restore the pre-deploy snapshot and rerun migrations from a single runner'):
            self.migrate_to_0013()

        # The whole migration rolled back: both rows and the link are still there.
        self.assertEqual(
            set(self.CatalogItem.objects.filter(catalog__isnull=True).values_list('pk', flat=True)),
            {linked.pk, unlinked.pk})
        self.assertTrue(self.Catalog.objects.filter(items=linked).exists())
        # Let the cleanup migrate forward.
        self.CatalogItem.objects.filter(pk__in=[linked.pk, unlinked.pk]).delete()

    def test_unlinked_catalog_null_row_is_deleted(self):
        unlinked = self.item(self.master('Unlinked'))
        kept_entity_pk = unlinked.entity_id

        self.migrate_to_0013()

        executor = MigrationExecutor(connection)
        apps = executor.loader.project_state(STATE_0013).apps
        self.assertFalse(apps.get_model('catalog', 'CatalogItem').objects.filter(
            pk=unlinked.pk).exists())
        # The master Entity stays.
        self.assertTrue(apps.get_model('domain', 'Entity').objects.filter(
            pk=kept_entity_pk).exists())
