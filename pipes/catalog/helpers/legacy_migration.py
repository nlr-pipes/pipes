"""Split shared CatalogItem rows into one row per catalog (ADR 0029 §13, step 2).

Used by migration 0012 and by the `catalog_migration_report` dry-run command.
Every function here works on HISTORICAL models passed in as `apps` (the state
at catalog 0011, where `Catalog.items`, `CatalogGroup.items`,
`CatalogCurationItem` and `CatalogItem.entity_version` still exist). Never
import live models in this module: migration 0012 imports it, and the live
models drop those structures later.
"""
import copy
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from django.utils import timezone

from pipes.catalog.helpers.fingerprint import metadata_fingerprint

STATUS_MAP = {
    'uncurated': 'curation_required',
    'in_curation': 'in_curation',
    'curated': 'version_curated',
}
REVERSE_STATUS_MAP = {new: old for old, new in STATUS_MAP.items()}
LIVE_STATUS = 'version_curated'
FALLBACK_STATUS = 'curation_required'


@dataclass
class MigrationReport:
    items_before: int = 0
    items_after: int = 0
    rows_created: int = 0
    orphans_dropped: int = 0
    status_before: Counter = field(default_factory=Counter)
    status_after: Counter = field(default_factory=Counter)
    rows_per_catalog: Counter = field(default_factory=Counter)
    orphan_item_pks: list = field(default_factory=list)
    # Orphans (in no catalog) whose own note is lost with the row.
    orphans_with_notes: list = field(default_factory=list)
    # Dropped duplicate loser pk -> the kept item pk its note was merged into.
    orphan_merged_into: dict = field(default_factory=dict)
    # (item pk, catalog pk, group pks); the first group pk is the one kept.
    multi_group_items: list = field(default_factory=list)
    # (catalog pk, entity pk, item pks); the newest item is kept.
    duplicate_pairs: list = field(default_factory=list)
    # (catalog pk, entity pk, kept item pk, [(item pk, old status, approved_public)]).
    duplicate_pair_details: list = field(default_factory=list)
    # (catalog pk, loser item pk, group pks, kept item pk): memberships the loser loses.
    duplicate_loser_groups: list = field(default_factory=list)
    # (catalog pk, item pk, status, has note, curated_by pk) for curation rows whose
    # item is no longer in that catalog. Migration 0013 deletes them.
    stale_curation_rows: list = field(default_factory=list)
    public_without_curated: list = field(default_factory=list)
    # (item pk, group pk) for a group whose catalog the item isn't in.
    cross_catalog_groups: list = field(default_factory=list)

    def lines(self):
        out = [
            'Catalog migration report (ADR 0029 §13)',
            f'Catalog items before: {self.items_before}',
            f'Catalog items after: {self.items_after}',
            f'Rows created for further catalogs: {self.rows_created}',
            f'Items dropped because they are in no catalog: {self.orphans_dropped}',
        ]
        out += [self._orphan_line(pk) for pk in self.orphan_item_pks]
        out.append('Rows per catalog:')
        out += [f'  catalog #{pk}: {n}' for pk, n in sorted(self.rows_per_catalog.items())]
        out.append('Status before (per catalog link):')
        out += [f'  {s}: {n}' for s, n in sorted(self.status_before.items())]
        out.append('Status after:')
        out += [f'  {s}: {n}' for s, n in sorted(self.status_after.items())]
        out.append('Items in more than one group of a catalog (first by order, name kept): '
                   f'{len(self.multi_group_items)}')
        out += [f'  item #{i} in catalog #{c}: groups {g}' for i, c, g in self.multi_group_items]
        out.append('Duplicate (catalog, entity) pairs (newest item kept, notes merged): '
                   f'{len(self.duplicate_pairs)}')
        out += [self._duplicate_line(*detail) for detail in self.duplicate_pair_details]
        out.append('Group memberships lost by dropped duplicates: '
                   f'{len(self.duplicate_loser_groups)}')
        out += [f'  item #{i} in catalog #{c} (kept item #{w}): groups {g}'
                for c, i, g, w in self.duplicate_loser_groups]
        out.append('Approved Public with no curated catalog (cleared): '
                   f'{len(self.public_without_curated)}')
        out += [f'  item #{pk}' for pk in self.public_without_curated]
        out.append(f'Groups from another catalog (ignored): {len(self.cross_catalog_groups)}')
        out += [f'  item #{i} in group #{g}' for i, g in self.cross_catalog_groups]
        out.append('Curation rows for an item no longer in that catalog '
                   f'(deleted by the migration): {len(self.stale_curation_rows)}')
        out += [
            f'  catalog #{c}, item #{i}: {status}, {"has a note" if noted else "no note"}, '
            f'curated by {f"user #{by}" if by else "nobody"}'
            for c, i, status, noted, by in self.stale_curation_rows
        ]
        return out

    def _orphan_line(self, pk):
        if pk in self.orphan_merged_into:
            return f'  item #{pk} (duplicate; note merged into item #{self.orphan_merged_into[pk]})'
        if pk in self.orphans_with_notes:
            return f'  item #{pk} (has a note)'
        return f'  item #{pk}'

    @staticmethod
    def _duplicate_line(catalog_pk, entity_pk, kept_pk, states):
        parts = [
            f'item #{pk} {status}, {"Approved Public" if public else "not public"}'
            + (' (kept)' if pk == kept_pk else '')
            for pk, status, public in states
        ]
        return f'  catalog #{catalog_pk}, entity #{entity_pk}: ' + '; '.join(parts)


def _join_note(*parts):
    return '\n'.join(p.rstrip() for p in parts if p and p.strip())


def _format_time(value):
    return f'{timezone.localtime(value):%Y-%m-%d %H:%M}' if value else 'an unknown time'


def _metadata_by_item(EntityVersion, items):
    """item pk -> metadata dict from its entity_version, else the entity's current version."""
    by_version = dict(
        EntityVersion.objects
        .filter(pk__in={i.entity_version_id for i in items if i.entity_version_id})
        .values_list('pk', 'metadata')
    )
    missing = {i.entity_id for i in items
               if i.entity_version_id is None or i.entity_version_id not in by_version}
    by_entity = {}
    for entity_id, metadata in (
            EntityVersion.objects.filter(entity_id__in=missing)
            .order_by('entity_id', '-is_current', '-version')
            .values_list('entity_id', 'metadata')):
        by_entity.setdefault(entity_id, metadata)
    result = {}
    for item in items:
        metadata = by_version.get(item.entity_version_id)
        if metadata is None:
            metadata = by_entity.get(item.entity_id)
        result[item.pk] = metadata if metadata is not None else {}
    return result


def migrate_shared_items(apps, report):
    """Forward mapping. Writes per-catalog rows; leaves the old structures in place."""
    Catalog = apps.get_model('catalog', 'Catalog')
    CatalogGroup = apps.get_model('catalog', 'CatalogGroup')
    CatalogItem = apps.get_model('catalog', 'CatalogItem')
    CatalogCurationItem = apps.get_model('catalog', 'CatalogCurationItem')
    EntityVersion = apps.get_model('domain', 'EntityVersion')
    CatalogLink = Catalog.items.through
    GroupLink = CatalogGroup.items.through

    stamp = f'{timezone.localtime(timezone.now()):%Y-%m-%d %H:%M}'
    items = list(CatalogItem.objects.order_by('pk'))
    report.items_before = len(items)

    catalogs_of = defaultdict(list)
    for item_id, catalog_id in CatalogLink.objects.order_by('catalog_id').values_list(
            'catalogitem_id', 'catalog_id'):
        catalogs_of[item_id].append(catalog_id)
    original_catalogs = {pk: set(cats) for pk, cats in catalogs_of.items()}
    # A row that already has a catalog was split before. Its links to other
    # catalogs are leftovers of that split (rows created then hold them), so
    # it keeps only its own catalog. Splitting it again would duplicate rows.
    for item in items:
        if item.catalog_id is not None:
            catalogs_of[item.pk] = (
                [item.catalog_id] if item.catalog_id in original_catalogs.get(item.pk, ())
                else [])

    curation = {(c.catalog_id, c.item_id): c for c in CatalogCurationItem.objects.all()}
    for (catalog_id, item_id), entry in sorted(curation.items()):
        if catalog_id not in original_catalogs.get(item_id, set()):
            report.stale_curation_rows.append(
                (catalog_id, item_id, entry.status, bool((entry.note or '').strip()),
                 entry.curated_by_id))

    def old_status(catalog_id, item_id):
        entry = curation.get((catalog_id, item_id))
        return entry.status if entry else 'uncurated'

    def new_status(catalog_id, item_id):
        return STATUS_MAP.get(old_status(catalog_id, item_id), FALLBACK_STATUS)

    for item in items:
        for catalog_id in catalogs_of.get(item.pk, []):
            report.status_before[old_status(catalog_id, item.pk)] += 1

    groups = {g.pk: g for g in CatalogGroup.objects.all()}
    groups_of = defaultdict(list)
    for item_id, group_id in GroupLink.objects.values_list('catalogitem_id', 'cataloggroup_id'):
        groups_of[item_id].append(group_id)
    for item in items:
        for group_id in sorted(groups_of.get(item.pk, [])):
            if groups[group_id].catalog_id not in original_catalogs.get(item.pk, set()):
                report.cross_catalog_groups.append((item.pk, group_id))

    # Duplicate (catalog, entity) pairs: the newest item keeps the catalog.
    by_pair = defaultdict(list)
    for item in items:
        for catalog_id in catalogs_of.get(item.pk, []):
            by_pair[(catalog_id, item.entity_id)].append(item)
    merged_notes = defaultdict(list)
    for (catalog_id, entity_id), pair_items in sorted(by_pair.items()):
        if len(pair_items) < 2:
            continue
        winner = max(pair_items, key=lambda i: (i.created_at, i.pk))
        ordered = sorted(pair_items, key=lambda i: i.pk)
        report.duplicate_pairs.append((catalog_id, entity_id, [i.pk for i in ordered]))
        report.duplicate_pair_details.append((
            catalog_id, entity_id, winner.pk,
            [(i.pk, old_status(catalog_id, i.pk), i.approved_public) for i in ordered],
        ))
        for loser in ordered:
            if loser.pk == winner.pk:
                continue
            catalogs_of[loser.pk].remove(catalog_id)
            lost_groups = sorted(g for g in groups_of.get(loser.pk, [])
                                 if groups[g].catalog_id == catalog_id)
            if lost_groups:
                report.duplicate_loser_groups.append(
                    (catalog_id, loser.pk, lost_groups, winner.pk))
            if not catalogs_of[loser.pk]:
                report.orphan_merged_into[loser.pk] = winner.pk
            entry = curation.get((catalog_id, loser.pk))
            merged_notes[(catalog_id, winner.pk)] += [
                loser.note,
                entry.note if entry else '',
                f'{stamp} · system · Merged duplicate shared catalog item #{loser.pk} '
                f'(was {old_status(catalog_id, loser.pk)} in this catalog)',
            ]

    public_cleared = set()
    for item in items:
        cats = catalogs_of.get(item.pk, [])
        if item.approved_public and not any(
                new_status(c, item.pk) == LIVE_STATUS for c in cats):
            report.public_without_curated.append(item.pk)
            public_cleared.add(item.pk)

    metadata_of = _metadata_by_item(EntityVersion, items)

    for item in items:
        cats = catalogs_of.get(item.pk, [])
        if not cats:
            if item.catalog_id is not None:
                continue  # Already a per-catalog row; nothing to split.
            CatalogItem.objects.filter(pk=item.pk).delete()
            report.orphans_dropped += 1
            report.orphan_item_pks.append(item.pk)
            if item.pk not in report.orphan_merged_into and (item.note or '').strip():
                report.orphans_with_notes.append(item.pk)
            continue

        public_line = ''
        if item.pk in public_cleared:
            who = f'user #{item.published_by_id}' if item.published_by_id else 'an unknown user'
            public_line = (
                f'{stamp} · system · Approved Public cleared: no catalog had this item as '
                f'Curated (published by {who} at {_format_time(item.published_at)})'
            )

        # This row's own migration marker means it was migrated before, then reversed.
        rerun = f'· system · Migrated from shared catalog item #{item.pk}' in (item.note or '')
        existing_lines = {line.rstrip() for line in (item.note or '').split('\n')}

        for index, catalog_id in enumerate(cats):
            entry = curation.get((catalog_id, item.pk))
            curation_note = (entry.note or '') if entry else ''
            if curation_note and rerun:
                # Re-run after a reverse: drop only lines the note already holds verbatim.
                curation_note = '\n'.join(
                    line for line in curation_note.split('\n')
                    if line.rstrip() not in existing_lines)
            status = new_status(catalog_id, item.pk)
            is_live = status == LIVE_STATUS
            keeps_public = item.approved_public and is_live
            metadata = copy.deepcopy(metadata_of[item.pk])
            fingerprint = metadata_fingerprint(metadata)
            fields = {
                'catalog_id': catalog_id,
                'group_id': _pick_group(item.pk, catalog_id, groups_of, groups, report),
                'status': status,
                'live_metadata': metadata if is_live else None,
                'live_fingerprint': fingerprint if is_live else '',
                'pending_metadata': None if is_live else metadata,
                'pending_fingerprint': '' if is_live else fingerprint,
                'approved_public': keeps_public,
                'published_by_id': item.published_by_id if keeps_public else None,
                'published_at': item.published_at if keeps_public else None,
                'curated_by_id': entry.curated_by_id if entry else None,
                'curated_at': entry.curated_at if entry else None,
                'note': _join_note(
                    item.note,
                    curation_note,
                    f'{stamp} · system · Migrated from shared catalog item #{item.pk}',
                    public_line,
                    *merged_notes.get((catalog_id, item.pk), []),
                ),
            }
            if index == 0:
                CatalogItem.objects.filter(pk=item.pk).update(**fields)
                continue
            row = CatalogItem.objects.create(
                entity_id=item.entity_id,
                entity_version_id=item.entity_version_id,
                created_by_id=item.created_by_id,
                **fields,
            )
            # created_at is auto_now_add, so restore the original "added at" afterwards.
            CatalogItem.objects.filter(pk=row.pk).update(created_at=item.created_at)
            report.rows_created += 1

    report.items_after = CatalogItem.objects.count()
    migrated = CatalogItem.objects.filter(catalog__isnull=False)
    report.status_after = Counter(migrated.values_list('status', flat=True))
    report.rows_per_catalog = Counter(migrated.values_list('catalog_id', flat=True))


def _pick_group(item_pk, catalog_id, groups_of, groups, report):
    in_catalog = sorted(
        (groups[g] for g in groups_of.get(item_pk, []) if groups[g].catalog_id == catalog_id),
        key=lambda g: (g.order, g.name, g.pk),
    )
    if len(in_catalog) > 1:
        report.multi_group_items.append((item_pk, catalog_id, [g.pk for g in in_catalog]))
    return in_catalog[0].pk if in_catalog else None


def reverse_shared_items(apps, schema_editor):
    """Best-effort reverse: make the old structures match the per-catalog rows.

    Archive state, pending copies distinct from live, and history can't be
    represented in the old schema; a pre-deploy DB snapshot is the supported
    rollback (ADR 0029 §13).
    """
    Catalog = apps.get_model('catalog', 'Catalog')
    CatalogGroup = apps.get_model('catalog', 'CatalogGroup')
    CatalogItem = apps.get_model('catalog', 'CatalogItem')
    CatalogCurationItem = apps.get_model('catalog', 'CatalogCurationItem')
    EntityVersion = apps.get_model('domain', 'EntityVersion')
    CatalogLink = Catalog.items.through
    GroupLink = CatalogGroup.items.through

    rows = list(CatalogItem.objects.filter(catalog__isnull=False).order_by('pk'))
    row_catalog = {row.pk: row.catalog_id for row in rows}
    group_catalog = dict(CatalogGroup.objects.values_list('pk', 'catalog_id'))

    # Unlink each row from catalogs other than its own (the split's further catalogs).
    for link_pk, item_id, catalog_id in CatalogLink.objects.filter(
            catalogitem_id__in=row_catalog).values_list('pk', 'catalogitem_id', 'catalog_id'):
        if catalog_id != row_catalog[item_id]:
            CatalogLink.objects.filter(pk=link_pk).delete()
            GroupLink.objects.filter(
                catalogitem_id=item_id, cataloggroup__catalog_id=catalog_id).delete()

    for row in rows:
        CatalogLink.objects.get_or_create(catalog_id=row.catalog_id, catalogitem_id=row.pk)
        CatalogCurationItem.objects.update_or_create(
            catalog_id=row.catalog_id, item_id=row.pk,
            defaults={
                'status': REVERSE_STATUS_MAP.get(row.status, 'uncurated'),
                'curated_by_id': row.curated_by_id,
                'curated_at': row.curated_at,
            },
        )
        if row.group_id and group_catalog.get(row.group_id) == row.catalog_id:
            GroupLink.objects.get_or_create(cataloggroup_id=row.group_id, catalogitem_id=row.pk)
        if row.entity_version_id is None:
            version = (EntityVersion.objects.filter(entity_id=row.entity_id)
                       .order_by('-is_current', '-version').first())
            if version is not None:
                CatalogItem.objects.filter(pk=row.pk).update(entity_version_id=version.pk)
