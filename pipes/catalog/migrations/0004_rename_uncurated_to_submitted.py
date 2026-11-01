from django.db import migrations, models


def rename_forward(apps, schema_editor):
    CatalogItem = apps.get_model('catalog', 'CatalogItem')
    CatalogCurationItem = apps.get_model('catalog', 'CatalogCurationItem')
    CatalogItem.objects.filter(status='uncurated').update(status='submitted')
    CatalogCurationItem.objects.filter(status='uncurated').update(status='submitted')


def rename_backward(apps, schema_editor):
    CatalogItem = apps.get_model('catalog', 'CatalogItem')
    CatalogCurationItem = apps.get_model('catalog', 'CatalogCurationItem')
    CatalogItem.objects.filter(status='submitted').update(status='uncurated')
    CatalogCurationItem.objects.filter(status='submitted').update(status='uncurated')


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0003_catalogcurationitem'),
    ]

    operations = [
        migrations.RunPython(rename_forward, rename_backward),
        migrations.AlterField(
            model_name='catalogitem',
            name='status',
            field=models.CharField(choices=[('submitted', 'Submitted'), ('in_curation', 'In Curation'), ('curated', 'Curated')], default='submitted', max_length=20, verbose_name='Status'),
        ),
        migrations.AlterField(
            model_name='catalogcurationitem',
            name='status',
            field=models.CharField(choices=[('submitted', 'Submitted'), ('in_curation', 'In Curation'), ('curated', 'Curated')], default='submitted', max_length=20, verbose_name='Status'),
        ),
    ]
