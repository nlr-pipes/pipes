"""
One-off data rewrite for the IFAC -> GSC family rename (stored text and JSON).

The family-name columns (Family, FamilyKind, Entity, ConfigRecord, DiagramRecord)
are handled by the SQL that accompanies the rename. This script rewrites the
strings that sit inside stored content:

  * EntityVersion.metadata                      (JSON, string values)
  * CatalogItem.live_metadata / pending_metadata (JSON, string values)
  * DiagramRecord.data                          (JSON, string values)
  * ConfigRecord.data                           (raw TOML/JSON/YAML text)

Catalog fingerprints are SHA-256 digests of master metadata, so rewriting the
metadata would make every item look "master changed". The script therefore also
re-keys CatalogItem.live_fingerprint / pending_fingerprint / dismissed_fingerprint
and pre_approved_fingerprint: each old digest of a known metadata document is
replaced by the digest of that same document after the rewrite. A digest of a
document that no longer exists (an older master version) cannot be recomputed and
is left alone; it already differed from the master, so the notice is unchanged.

It is a dry run unless --apply is given: the writes happen inside a transaction
that is rolled back. With --apply everything is committed in one transaction.
Updates bypass auto_now, so updated_at / updated_by stay as they were.
History notes (`note` columns) are audit text and are not touched.

Usage (from the project root, inside the app container):
    docker compose exec app python scripts/rename_ifac_to_gsc_data.py            # dry run
    docker compose exec app python scripts/rename_ifac_to_gsc_data.py --apply

Delete this script once the rename has been applied everywhere.
"""

import argparse
import os
import re
import sys

_PATTERNS = (
    (re.compile(r'(?<![A-Za-z])ifac(?!t)'), 'gsc'),
    (re.compile(r'Ifac(?!t)'), 'Gsc'),
    (re.compile(r'IFAC(?!T)'), 'GSC'),
)


def replace_text(text):
    """Rename ifac/Ifac/IFAC in one string; 'artifact' and 'ifact' are left alone."""
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def transform(value):
    """Return a copy of a JSON value with every string value renamed (keys are kept)."""
    if isinstance(value, str):
        return replace_text(value)
    if isinstance(value, list):
        return [transform(v) for v in value]
    if isinstance(value, dict):
        return {k: transform(v) for k, v in value.items()}
    return value


def _setup_django():
    project_root = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    sys.path.insert(0, project_root)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'pipes.settings.local')
    import django
    django.setup()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--apply', action='store_true', help='write the changes (default: dry run)')
    args = parser.parse_args()

    _setup_django()
    from django.db import transaction
    from pipes.catalog.helpers.fingerprint import metadata_fingerprint
    from pipes.catalog.helpers.lifecycle import _strip_text_leaves
    from pipes.catalog.models import CatalogItem
    from pipes.config.models import ConfigRecord
    from pipes.diagram.models import DiagramRecord
    from pipes.domain.models import EntityVersion

    counts = {}

    def bump(label):
        counts[label] = counts.get(label, 0) + 1

    with transaction.atomic():
        # 1. Every metadata document that has a fingerprint: old digest -> new digest.
        fp_map, strip_fp_map = {}, {}

        def remember(doc):
            if doc is None:
                return
            new = transform(doc)
            if new != doc:
                fp_map[metadata_fingerprint(doc)] = metadata_fingerprint(new)
                strip_fp_map[metadata_fingerprint(_strip_text_leaves(doc))] = \
                    metadata_fingerprint(_strip_text_leaves(new))

        for meta in EntityVersion.objects.values_list('metadata', flat=True).iterator():
            remember(meta)
        for live, pending in CatalogItem.objects.values_list('live_metadata', 'pending_metadata').iterator():
            remember(live)
            remember(pending)

        # 2. Metadata JSON and the digests that track it.
        for pk, meta in EntityVersion.objects.values_list('pk', 'metadata').iterator():
            new = transform(meta)
            if new != meta:
                EntityVersion.objects.filter(pk=pk).update(metadata=new)
                bump('EntityVersion.metadata')

        for item in CatalogItem.objects.all().iterator():
            changes = {}
            for field in ('live_metadata', 'pending_metadata'):
                old = getattr(item, field)
                new = transform(old)
                if new != old:
                    changes[field] = new
                    bump(f'CatalogItem.{field}')
            for field in ('live_fingerprint', 'pending_fingerprint', 'dismissed_fingerprint'):
                old = getattr(item, field)
                if old in fp_map:
                    changes[field] = fp_map[old]
                    bump(f'CatalogItem.{field}')
            if item.pre_approved_fingerprint in strip_fp_map:
                changes['pre_approved_fingerprint'] = strip_fp_map[item.pre_approved_fingerprint]
                bump('CatalogItem.pre_approved_fingerprint')
            if changes:
                CatalogItem.objects.filter(pk=item.pk).update(**changes)

        # 3. Diagram JSON and raw config text.
        for pk, data in DiagramRecord.objects.values_list('pk', 'data').iterator():
            new = transform(data)
            if new != data:
                DiagramRecord.objects.filter(pk=pk).update(data=new)
                bump('DiagramRecord.data')

        for pk, data in ConfigRecord.objects.values_list('pk', 'data').iterator():
            if data:
                new = replace_text(data)
                if new != data:
                    ConfigRecord.objects.filter(pk=pk).update(data=new)
                    bump('ConfigRecord.data')

        if not args.apply:
            transaction.set_rollback(True)

    print('Rows %s:' % ('updated' if args.apply else 'that would be updated (dry run, nothing written)'))
    for label in sorted(counts):
        print(f'  {label:<36}{counts[label]}')
    if not counts:
        print('  none')


if __name__ == '__main__':
    main()
