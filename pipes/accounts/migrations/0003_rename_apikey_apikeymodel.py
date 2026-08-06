from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0002_apikey'),
    ]

    operations = [
        migrations.RenameModel(
            old_name='APIKey',
            new_name='APIKeyModel',
        ),
    ]
