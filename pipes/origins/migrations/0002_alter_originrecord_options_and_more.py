from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('origins', '0001_initial'),
    ]

    operations = [
        migrations.AlterModelOptions(
            name='originrecord',
            options={'verbose_name': 'Origin Record', 'verbose_name_plural': 'Origin Records'},
        ),
    ]
