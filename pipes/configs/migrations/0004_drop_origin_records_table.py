from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('configs', '0003_configrecord_entities'),
    ]

    operations = [
        migrations.RunSQL(
            sql='DROP TABLE IF EXISTS pipes_origin_records CASCADE;',
            reverse_sql='',  # irreversible
        ),
    ]
