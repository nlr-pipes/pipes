import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def backfill_curation_items(apps, schema_editor):
    Catalog = apps.get_model('catalog', 'Catalog')
    CatalogCurationItem = apps.get_model('catalog', 'CatalogCurationItem')
    for catalog in Catalog.objects.prefetch_related('items').all():
        CatalogCurationItem.objects.bulk_create([
            CatalogCurationItem(catalog=catalog, item=item, status=item.status)
            for item in catalog.items.all()
        ], ignore_conflicts=True)


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0002_catalogitem_status'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='CatalogCurationItem',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('status', models.CharField(choices=[('uncurated', 'Uncurated'), ('in_curation', 'In Curation'), ('curated', 'Curated')], default='uncurated', max_length=20, verbose_name='Status')),
                ('note', models.TextField(blank=True, verbose_name='Note')),
                ('curated_at', models.DateTimeField(null=True, verbose_name='Curated At')),
                ('catalog', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='curation_items', to='catalog.catalog', verbose_name='Catalog')),
                ('item', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='curation_entries', to='catalog.catalogitem', verbose_name='Catalog Item')),
                ('curated_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='Curated By')),
            ],
            options={
                'verbose_name': 'Catalog Curation Item',
                'verbose_name_plural': 'Catalog Curation Items',
                'db_table': 'pipes_catalog_curation_items',
            },
        ),
        migrations.AlterUniqueTogether(
            name='catalogcurationitem',
            unique_together={('catalog', 'item')},
        ),
        migrations.RunPython(backfill_curation_items, migrations.RunPython.noop),
    ]
