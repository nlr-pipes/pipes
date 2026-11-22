"""Split shared CatalogItem rows into one row per catalog (ADR 0029 §13, step 2).

Dry-run this against a copy of the deployed database first:
    manage.py migrate catalog 0011 && manage.py catalog_migration_report
"""
from django.db import migrations

from pipes.catalog.helpers.legacy_migration import (
    MigrationReport, migrate_shared_items, reverse_shared_items,
)


def forward(apps, schema_editor):
    migrate_shared_items(apps, MigrationReport())


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0011_catalogitem_per_catalog_fields'),
    ]

    operations = [
        migrations.RunPython(forward, reverse_shared_items),
    ]
