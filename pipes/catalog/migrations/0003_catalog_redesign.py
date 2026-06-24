from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0002_catalogentry_is_public'),
        ('domain', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # Step 1: rename old model to new name
        migrations.RenameModel(
            old_name='CatalogEntry',
            new_name='CatalogItem',
        ),
        migrations.AlterModelOptions(
            name='catalogitem',
            options={
                'verbose_name': 'Catalog Item',
                'verbose_name_plural': 'Catalog Items',
                'ordering': ['-created_at'],
            },
        ),
        migrations.AlterModelTable(
            name='catalogitem',
            table='pipes_catalog_items',
        ),
        # Step 2: remove unique_together constraint (was set via Meta.unique_together)
        migrations.AlterUniqueTogether(
            name='catalogitem',
            unique_together=set(),
        ),
        # Step 3: remove old fields
        migrations.RemoveField(
            model_name='catalogitem',
            name='catalog_version',
        ),
        migrations.RemoveField(
            model_name='catalogitem',
            name='is_public',
        ),
        # Step 4: rename published_* fields to created_*
        migrations.RenameField(
            model_name='catalogitem',
            old_name='published_at',
            new_name='created_at',
        ),
        migrations.RenameField(
            model_name='catalogitem',
            old_name='published_by',
            new_name='created_by',
        ),
        # Step 4b: update field definitions to match model (RenameField preserves old definitions)
        migrations.AlterField(
            model_name='catalogitem',
            name='created_at',
            field=models.DateTimeField(auto_now_add=True, verbose_name='Created At'),
        ),
        migrations.AlterField(
            model_name='catalogitem',
            name='created_by',
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='+',
                to=settings.AUTH_USER_MODEL,
                verbose_name='Created By',
            ),
        ),
        # Step 5: update related_names on entity and entity_version FKs
        migrations.AlterField(
            model_name='catalogitem',
            name='entity',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name='catalog_items',
                to='domain.entity',
                verbose_name='Entity',
            ),
        ),
        migrations.AlterField(
            model_name='catalogitem',
            name='entity_version',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name='catalog_items',
                to='domain.entityversion',
                verbose_name='Entity Version',
            ),
        ),
        # Step 6: create Catalog model
        migrations.CreateModel(
            name='Catalog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=256, verbose_name='Name')),
                ('description', models.TextField(blank=True, verbose_name='Description')),
                ('is_public', models.BooleanField(default=False, verbose_name='Is Public')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='Created At')),
                ('created_by', models.ForeignKey(
                    null=True, on_delete=django.db.models.deletion.SET_NULL,
                    related_name='+', to=settings.AUTH_USER_MODEL, verbose_name='Created By',
                )),
                ('items', models.ManyToManyField(
                    blank=True, related_name='catalogs',
                    to='catalog.catalogitem', verbose_name='Items',
                )),
            ],
            options={
                'verbose_name': 'Catalog',
                'verbose_name_plural': 'Catalogs',
                'db_table': 'pipes_catalogs',
                'ordering': ['name'],
            },
        ),
        # Step 7: create CatalogGroup model
        migrations.CreateModel(
            name='CatalogGroup',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=256, verbose_name='Name')),
                ('description', models.TextField(blank=True, verbose_name='Description')),
                ('order', models.PositiveIntegerField(default=0, verbose_name='Order')),
                ('catalog', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='groups', to='catalog.catalog', verbose_name='Catalog',
                )),
                ('items', models.ManyToManyField(
                    blank=True, related_name='catalog_groups',
                    to='catalog.catalogitem', verbose_name='Items',
                )),
            ],
            options={
                'verbose_name': 'Catalog Group',
                'verbose_name_plural': 'Catalog Groups',
                'db_table': 'pipes_catalog_groups',
                'ordering': ['catalog', 'order', 'name'],
            },
        ),
    ]
