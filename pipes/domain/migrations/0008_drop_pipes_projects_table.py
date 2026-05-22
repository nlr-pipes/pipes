from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('domain', '0007_entity_is_active_is_public'),
    ]

    operations = [
        migrations.RunSQL(
            sql="DROP TABLE IF EXISTS pipes_projects;",
            reverse_sql="",  # No reverse — clean-slate deletion
        ),
    ]
