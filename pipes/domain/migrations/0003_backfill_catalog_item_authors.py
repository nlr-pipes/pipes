from django.db import migrations

CATALOG_KINDS = ('catalog_model', 'catalog_dataset')


def backfill_authors_forward(apps, schema_editor):
    EntityVersion = apps.get_model('domain', 'EntityVersion')
    versions = EntityVersion.objects.filter(entity__kind__in=CATALOG_KINDS)
    to_update = []
    for ev in versions.iterator():
        if 'authors' not in ev.metadata:
            ev.metadata['authors'] = []
            to_update.append(ev)
    EntityVersion.objects.bulk_update(to_update, ['metadata'], batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ('domain', '0002_entity_updated_at_entity_updated_by_and_more'),
    ]

    operations = [
        migrations.RunPython(backfill_authors_forward, migrations.RunPython.noop),
    ]
