from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='catalogentry',
            name='is_public',
            field=models.BooleanField(default=False, verbose_name='Is Public'),
        ),
    ]
