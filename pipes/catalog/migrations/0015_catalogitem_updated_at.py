from django.db import migrations, models
from django.db.models.functions import Coalesce, Greatest
import django.utils.timezone


def backfill_updated_at(apps, schema_editor):
    """Set each existing row to its latest known timestamp (never "now")."""
    CatalogItem = apps.get_model('catalog', 'CatalogItem')
    stamps = [
        Coalesce(name, 'created_at')
        for name in ('curation_started_at', 'curated_at', 'published_at', 'archived_at')
    ]
    CatalogItem.objects.update(updated_at=Greatest('created_at', *stamps))


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0014_catalogitem_version_name'),
    ]

    operations = [
        migrations.AddField(
            model_name='catalogitem',
            name='updated_at',
            field=models.DateTimeField(auto_now=True, default=django.utils.timezone.now,
                                       verbose_name='Updated At'),
            preserve_default=False,
        ),
        migrations.RunPython(backfill_updated_at, migrations.RunPython.noop),
    ]
