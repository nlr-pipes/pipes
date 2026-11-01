from django.db import migrations, models


def rename_forward(apps, schema_editor):
    CatalogCurationItem = apps.get_model('catalog', 'CatalogCurationItem')
    CatalogCurationItem.objects.filter(status='submitted').update(status='uncurated')


def rename_backward(apps, schema_editor):
    CatalogCurationItem = apps.get_model('catalog', 'CatalogCurationItem')
    CatalogCurationItem.objects.filter(status='uncurated').update(status='submitted')


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0004_rename_uncurated_to_submitted'),
    ]

    operations = [
        migrations.RunPython(rename_forward, rename_backward),
        migrations.AlterField(
            model_name='catalogcurationitem',
            name='status',
            field=models.CharField(choices=[('uncurated', 'Uncurated'), ('in_curation', 'In Curation'), ('curated', 'Curated')], default='uncurated', max_length=20, verbose_name='Status'),
        ),
        migrations.RemoveField(
            model_name='catalogitem',
            name='status',
        ),
    ]
