"""Tests for catalog migration 0003, the shared-item split (ADR 0029 §13).

Each test builds data in the deployed catalog 0002 schema (one shared
CatalogItem per master with a single `status`, catalog and group membership
through `Catalog.items` / `CatalogGroup.items`), then runs the real 0003
migration and checks the per-catalog rows it leaves behind.
"""
import re
from contextlib import redirect_stdout
from datetime import timedelta
from io import StringIO

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone

from pipes.catalog.helpers.fingerprint import metadata_fingerprint

STATE_0002 = ('catalog', '0002_catalogitem_status')
STATE_0003 = ('catalog', '0003_per_catalog_items')
MIGRATED_RE = re.compile(
    r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2} · system · Migrated from shared catalog item #(\d+)$'
)


class LegacyMigrationTestBase(TransactionTestCase):
    def setUp(self):
        # Registered first so a later setUp failure can't leave the test DB at 0002.
        self.addCleanup(self.migrate_to_latest)
        executor = MigrationExecutor(connection)
        executor.migrate([STATE_0002])
        executor.loader.build_graph()
        # Other apps stay at their latest migration, as they will be when 0003 runs.
        others = [n for n in executor.loader.graph.leaf_nodes() if n[0] != 'catalog']
        self.use_apps(executor.loader.project_state([STATE_0002, *others]).apps)

    @staticmethod
    def migrate_to_latest():
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def use_apps(self, apps):
        self.User = apps.get_model('auth', 'User')
        self.Entity = apps.get_model('domain', 'Entity')
        self.EntityVersion = apps.get_model('domain', 'EntityVersion')
        self.Catalog = apps.get_model('catalog', 'Catalog')
        self.CatalogGroup = apps.get_model('catalog', 'CatalogGroup')
        self.CatalogItem = apps.get_model('catalog', 'CatalogItem')

    # -- fixtures built with the deployed (0002) structures --------------------

    def user(self, username):
        return self.User.objects.create(username=username, email=f'{username}@example.com')

    def master(self, name, metadata=None):
        entity = self.Entity.objects.create(family='default', kind='catalog_model', name=name)
        self.EntityVersion.objects.create(
            entity=entity, version=1, is_current=True,
            metadata={'name': name} if metadata is None else metadata,
        )
        return entity

    def item(self, entity, status='uncurated', note='', created_at=None, created_by=None):
        version = self.EntityVersion.objects.get(entity=entity, is_current=True)
        item = self.CatalogItem.objects.create(
            entity=entity, entity_version=version, status=status, note=note,
            created_by=created_by,
        )
        if created_at is not None:
            self.CatalogItem.objects.filter(pk=item.pk).update(created_at=created_at)
            item.refresh_from_db()
        return item

    def catalog(self, name, items=()):
        catalog = self.Catalog.objects.create(name=name)
        catalog.items.add(*items)
        return catalog

    def group(self, catalog, name, order=0, items=()):
        group = self.CatalogGroup.objects.create(catalog=catalog, name=name, order=order)
        group.items.add(*items)
        return group

    def run_migration(self):
        """Apply 0003; switch to its models and return what it printed."""
        out = StringIO()
        with redirect_stdout(out):
            executor = MigrationExecutor(connection)
            executor.migrate([STATE_0003])
        executor.loader.build_graph()
        self.use_apps(executor.loader.project_state(STATE_0003).apps)
        return out.getvalue()

    def rows_for(self, entity):
        return list(self.CatalogItem.objects.filter(entity_id=entity.pk).order_by('catalog_id'))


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
            items[old_status] = self.item(entity, status=old_status)
            self.catalog(f'C-{old_status}', items=[items[old_status]])

        self.run_migration()

        for old_status, (new_status, slot) in expected.items():
            row = self.CatalogItem.objects.get(pk=items[old_status].pk)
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
            self.assertFalse(row.approved_public)
            self.assertEqual(self.rows_for(row.entity), [row])

    def test_item_in_several_catalogs_splits_into_one_row_per_catalog(self):
        adder = self.user('adam')
        created_at = timezone.now() - timedelta(days=30)
        entity = self.master('M')
        item = self.item(entity, status='curated', created_by=adder, created_at=created_at)
        c1, c2, c3 = (self.catalog(name, items=[item]) for name in ('C1', 'C2', 'C3'))

        out = self.run_migration()

        rows = self.rows_for(entity)
        self.assertEqual([r.catalog_id for r in rows], [c1.pk, c2.pk, c3.pk])
        self.assertEqual(rows[0].pk, item.pk)
        for row in rows:
            self.assertEqual(row.status, 'version_curated')
            self.assertEqual(row.live_metadata, {'name': 'M'})
            self.assertEqual(row.created_by_id, adder.pk)
            self.assertEqual(row.created_at, created_at)
        self.assertIn('Rows created for further catalogs: 2', out)

    def test_orphan_item_row_deleted_entity_kept(self):
        entity = self.master('Orphan')
        item = self.item(entity, note='lonely')

        out = self.run_migration()

        self.assertFalse(self.CatalogItem.objects.filter(pk=item.pk).exists())
        self.assertTrue(self.Entity.objects.filter(pk=entity.pk).exists())
        self.assertIn(f'item #{item.pk} (has a note)', out)

    def test_first_group_by_order_kept_and_multi_group_reported(self):
        item = self.item(self.master('M'))
        catalog = self.catalog('C1', items=[item])
        z = self.group(catalog, 'Zeta', order=2, items=[item])
        b = self.group(catalog, 'Beta', order=1, items=[item])
        a = self.group(catalog, 'Alpha', order=1, items=[item])

        out = self.run_migration()

        self.assertEqual(self.CatalogItem.objects.get(pk=item.pk).group_id, a.pk)
        self.assertIn(f'item #{item.pk} in catalog #{catalog.pk}: groups {[a.pk, b.pk, z.pk]}', out)

    def test_group_from_other_catalog_ignored_and_reported(self):
        item = self.item(self.master('M'))
        c1 = self.catalog('C1', items=[item])
        foreign = self.group(self.catalog('Other'), 'Foreign', items=[item])

        out = self.run_migration()

        row = self.CatalogItem.objects.get(pk=item.pk)
        self.assertEqual(row.catalog_id, c1.pk)
        self.assertIsNone(row.group_id)
        self.assertIn(f'item #{item.pk} in group #{foreign.pk}', out)

    def test_group_follows_each_catalog_row(self):
        entity = self.master('M')
        item = self.item(entity)
        self.catalog('C1', items=[item])
        c2 = self.catalog('C2', items=[item])
        g2 = self.group(c2, 'G2', items=[item])

        self.run_migration()

        row1, row2 = self.rows_for(entity)
        self.assertIsNone(row1.group_id)
        self.assertEqual(row2.group_id, g2.pk)

    def test_duplicate_catalog_entity_pair_keeps_newest_and_merges_notes(self):
        entity = self.master('M')
        old = self.item(entity, status='curated', note='old item note',
                        created_at=timezone.now() - timedelta(days=10))
        new = self.item(entity, status='uncurated', note='new item note',
                        created_at=timezone.now() - timedelta(days=1))
        catalog = self.catalog('C1', items=[old, new])
        elsewhere = self.catalog('C2', items=[old])

        out = self.run_migration()

        kept = self.CatalogItem.objects.get(catalog_id=catalog.pk, entity_id=entity.pk)
        self.assertEqual(kept.pk, new.pk)
        self.assertEqual(kept.status, 'curation_required')
        self.assertIn('new item note', kept.note)
        self.assertIn('old item note', kept.note)
        self.assertIn(f'Merged duplicate shared catalog item #{old.pk} (was curated)', kept.note)
        # The older item keeps its pk for the catalog it still uniquely belongs to.
        self.assertEqual(self.CatalogItem.objects.get(pk=old.pk).catalog_id, elsewhere.pk)
        self.assertEqual(self.CatalogItem.objects.filter(entity_id=entity.pk).count(), 2)
        self.assertIn(f'catalog #{catalog.pk}, entity #{entity.pk}: items {[old.pk, new.pk]}', out)

    def test_duplicate_loser_with_no_other_catalog_is_dropped(self):
        entity = self.master('M')
        old = self.item(entity, note='keep me', created_at=timezone.now() - timedelta(days=5))
        new = self.item(entity, created_at=timezone.now())
        catalog = self.catalog('C1', items=[old, new])
        group = self.group(catalog, 'G', items=[old])

        out = self.run_migration()

        self.assertFalse(self.CatalogItem.objects.filter(pk=old.pk).exists())
        self.assertIn('keep me', self.CatalogItem.objects.get(pk=new.pk).note)
        self.assertIn(f'item #{old.pk} (duplicate; note merged into item #{new.pk})', out)
        self.assertIn(f'item #{old.pk} in catalog #{catalog.pk} (kept item #{new.pk}): '
                      f'groups {[group.pk]}', out)

    def test_empty_metadata_does_not_error(self):
        entity = self.master('Empty', metadata={})
        item = self.item(entity, status='curated')
        self.catalog('C1', items=[item])

        self.run_migration()

        row = self.CatalogItem.objects.get(pk=item.pk)
        self.assertEqual(row.live_metadata, {})
        self.assertEqual(row.live_fingerprint, metadata_fingerprint({}))

    def test_unknown_old_status_maps_to_curation_required(self):
        item = self.item(self.master('M'), status='submitted')
        self.catalog('C1', items=[item])

        self.run_migration()

        self.assertEqual(self.CatalogItem.objects.get(pk=item.pk).status, 'curation_required')

    def test_note_keeps_item_note_plus_migration_line(self):
        entity = self.master('M')
        item = self.item(entity, note='item note')
        bare = self.item(self.master('Bare'))
        self.catalog('C1', items=[item, bare])
        self.catalog('C2', items=[item])

        self.run_migration()

        for row in self.rows_for(entity):
            first, migrated = row.note.split('\n')
            self.assertEqual(first, 'item note')
            self.assertEqual(MIGRATED_RE.match(migrated).group(1), str(item.pk))
        bare_row = self.CatalogItem.objects.get(pk=bare.pk)
        self.assertEqual(MIGRATED_RE.match(bare_row.note).group(1), str(bare.pk))

    def test_updated_at_backfilled_from_created_at(self):
        created_at = timezone.now() - timedelta(days=7)
        entity = self.master('M')
        item = self.item(entity, created_at=created_at)
        self.catalog('C1', items=[item])
        self.catalog('C2', items=[item])

        self.run_migration()

        for row in self.rows_for(entity):
            self.assertEqual(row.updated_at, created_at)

    def test_report_counts(self):
        a = self.item(self.master('A'), status='curated')
        b = self.item(self.master('B'), status='in_curation')
        self.item(self.master('Orphan'))
        c1 = self.catalog('C1', items=[a, b])
        c2 = self.catalog('C2', items=[a])

        out = self.run_migration()

        for line in (
            'Catalog items before: 3',
            'Catalog items after: 3',
            'Rows created for further catalogs: 1',
            'Items dropped because they are in no catalog: 1',
            f'catalog #{c1.pk}: 2',
            f'catalog #{c2.pk}: 1',
            'curated: 2',
            'in_curation: 1',
            'version_curated: 2',
        ):
            self.assertIn(line, out)

    def test_empty_database_prints_nothing(self):
        self.assertEqual(self.run_migration(), '')

    def test_reverse_refused_while_items_exist(self):
        self.catalog('C1', items=[self.item(self.master('M'))])
        self.run_migration()
        executor = MigrationExecutor(connection)
        with self.assertRaisesMessage(RuntimeError, 'restore the pre-deploy database snapshot'):
            executor.migrate([STATE_0002])
        self.assertEqual(self.CatalogItem.objects.count(), 1)
