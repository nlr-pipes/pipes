"""Split shared CatalogItem rows into one row per catalog (ADR 0029 §13).

Used only by migration 0003_per_catalog_items. Starting point is the deployed schema at catalog 0002:
one CatalogItem per master, shared by every catalog that lists it through
`Catalog.items`, grouped through `CatalogGroup.items`, with one `status`
(`uncurated`/`in_curation`/`curated`) for all of them.

Every function here works on HISTORICAL models passed in as `apps`, mid-way
through migration 0003: the new per-catalog fields exist and the old M2Ms and
`entity_version` are not dropped yet. Never import live models here.
"""
import copy
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from django.db.models import F
from django.utils import timezone

from pipes.catalog.helpers.fingerprint import metadata_fingerprint

STATUS_MAP = {
    'uncurated': 'curation_required',
    'in_curation': 'in_curation',
    'curated': 'version_curated',
}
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
    # (catalog pk, loser item pk, group pks, kept item pk): memberships the loser loses.
    duplicate_loser_groups: list = field(default_factory=list)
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
        out += [f'  catalog #{c}, entity #{e}: items {i}' for c, e, i in self.duplicate_pairs]
        out.append('Group memberships lost by dropped duplicates: '
                   f'{len(self.duplicate_loser_groups)}')
        out += [f'  item #{i} in catalog #{c} (kept item #{w}): groups {g}'
                for c, i, g, w in self.duplicate_loser_groups]
        out.append(f'Groups from another catalog (ignored): {len(self.cross_catalog_groups)}')
        out += [f'  item #{i} in group #{g}' for i, g in self.cross_catalog_groups]
        return out

    def _orphan_line(self, pk):
        if pk in self.orphan_merged_into:
            return f'  item #{pk} (duplicate; note merged into item #{self.orphan_merged_into[pk]})'
        if pk in self.orphans_with_notes:
            return f'  item #{pk} (has a note)'
        return f'  item #{pk}'


def _join_note(*parts):
    return '\n'.join(p.rstrip() for p in parts if p and p.strip())


def migrate_shared_items(apps, report):
    """Write one CatalogItem per (catalog, entity); leaves the old M2Ms in place."""
    Catalog = apps.get_model('catalog', 'Catalog')
    CatalogGroup = apps.get_model('catalog', 'CatalogGroup')
    CatalogItem = apps.get_model('catalog', 'CatalogItem')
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

    # One shared status per item before; every catalog copy starts from it.
    new_status = {item.pk: STATUS_MAP.get(item.status, FALLBACK_STATUS) for item in items}
    for item in items:
        report.status_before[item.status] += len(catalogs_of.get(item.pk, []))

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
            merged_notes[(catalog_id, winner.pk)] += [
                loser.note,
                f'{stamp} · system · Merged duplicate shared catalog item #{loser.pk} '
                f'(was {loser.status})',
            ]

    metadata_of = dict(
        EntityVersion.objects
        .filter(pk__in={i.entity_version_id for i in items})
        .values_list('pk', 'metadata')
    )

    for item in items:
        cats = catalogs_of.get(item.pk, [])
        if not cats:
            CatalogItem.objects.filter(pk=item.pk).delete()
            report.orphans_dropped += 1
            report.orphan_item_pks.append(item.pk)
            if item.pk not in report.orphan_merged_into and (item.note or '').strip():
                report.orphans_with_notes.append(item.pk)
            continue

        status = new_status[item.pk]
        is_live = status == LIVE_STATUS
        source = metadata_of.get(item.entity_version_id) or {}
        for index, catalog_id in enumerate(cats):
            metadata = copy.deepcopy(source)
            fingerprint = metadata_fingerprint(metadata)
            fields = {
                'catalog_id': catalog_id,
                'group_id': _pick_group(item.pk, catalog_id, groups_of, groups, report),
                'status': status,
                'live_metadata': metadata if is_live else None,
                'live_fingerprint': fingerprint if is_live else '',
                'pending_metadata': None if is_live else metadata,
                'pending_fingerprint': '' if is_live else fingerprint,
                'note': _join_note(
                    item.note,
                    f'{stamp} · system · Migrated from shared catalog item #{item.pk}',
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
            report.rows_created += 1
            # created_at is auto_now_add, so restore the original "added at" afterwards.
            CatalogItem.objects.filter(pk=row.pk).update(created_at=item.created_at)

    # updated_at was just added with the migration time; use each row's own date.
    CatalogItem.objects.update(updated_at=F('created_at'))

    report.items_after = CatalogItem.objects.count()
    report.status_after = Counter(CatalogItem.objects.values_list('status', flat=True))
    report.rows_per_catalog = Counter(CatalogItem.objects.values_list('catalog_id', flat=True))


def _pick_group(item_pk, catalog_id, groups_of, groups, report):
    in_catalog = sorted(
        (groups[g] for g in groups_of.get(item_pk, []) if groups[g].catalog_id == catalog_id),
        key=lambda g: (g.order, g.name, g.pk),
    )
    if len(in_catalog) > 1:
        report.multi_group_items.append((item_pk, catalog_id, [g.pk for g in in_catalog]))
    return in_catalog[0].pk if in_catalog else None
