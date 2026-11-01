from django.db import migrations


def promote_ungrouped_curators_forward(apps, schema_editor):
    AccessGroup = apps.get_model('access', 'AccessGroup')
    GroupResourceBinding = apps.get_model('access', 'GroupResourceBinding')
    GroupMembership = apps.get_model('access', 'GroupMembership')
    AccessRole = apps.get_model('access', 'AccessRole')
    Catalog = apps.get_model('catalog', 'Catalog')
    ContentType = apps.get_model('contenttypes', 'ContentType')

    catalog_ct = ContentType.objects.get_for_model(Catalog)

    curator_role = AccessRole.objects.filter(name='Curator').first()

    for binding in GroupResourceBinding.objects.filter(content_type=catalog_ct).select_related('group'):
        catalog = Catalog.objects.filter(pk=binding.object_id).first()
        if catalog is None:
            continue
        if binding.group.name != f'Curators of {catalog.name} (Ungrouped)':
            continue

        ungrouped_group = binding.group

        catalog_wide_name = f'Curators of {catalog.name}'
        catalog_wide_binding = GroupResourceBinding.objects.filter(
            content_type=catalog_ct, object_id=catalog.pk, group__name=catalog_wide_name,
        ).select_related('group').first()
        if catalog_wide_binding is not None:
            catalog_wide_group = catalog_wide_binding.group
        else:
            catalog_wide_group = AccessGroup.objects.create(name=catalog_wide_name)
            GroupResourceBinding.objects.create(
                group=catalog_wide_group, content_type=catalog_ct, object_id=catalog.pk,
            )

        for membership in GroupMembership.objects.filter(group=ungrouped_group):
            GroupMembership.objects.get_or_create(
                user=membership.user,
                group=catalog_wide_group,
                defaults={'role': curator_role},
            )

        ungrouped_group.delete()


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0005_remove_catalogitem_status_rename_curation_status'),
    ]

    operations = [
        migrations.RunPython(promote_ungrouped_curators_forward, migrations.RunPython.noop),
    ]
