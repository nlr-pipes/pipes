from django.db import migrations


def bump_admin_add_curator(apps, schema_editor):
    AccessRole = apps.get_model('access', 'AccessRole')
    AccessRole.objects.filter(name='Admin').update(level=5)
    AccessRole.objects.get_or_create(
        name='Curator',
        defaults={
            'level': 4,
            'description': (
                "Catalog curation only. May change a catalog item's curation "
                'status within catalogs they are explicitly assigned to curate.'
            ),
        },
    )


def revert_admin_remove_curator(apps, schema_editor):
    AccessRole = apps.get_model('access', 'AccessRole')
    AccessRole.objects.filter(name='Curator').delete()
    AccessRole.objects.filter(name='Admin').update(level=4)


class Migration(migrations.Migration):

    dependencies = [
        ('access', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(bump_admin_add_curator, revert_admin_remove_curator),
    ]
