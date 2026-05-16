from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def _migrate_members_to_group_membership(apps, schema_editor):
    AccessGroup = apps.get_model('access', 'AccessGroup')
    AccessRole = apps.get_model('access', 'AccessRole')
    GroupMembership = apps.get_model('access', 'GroupMembership')

    db_alias = schema_editor.connection.alias

    try:
        viewer_role = AccessRole.objects.using(db_alias).get(name='Viewer')
    except AccessRole.DoesNotExist:
        viewer_role = AccessRole.objects.using(db_alias).create(name='Viewer', level=1)
    for group in AccessGroup.objects.using(db_alias).all():
        for user in group.users.using(db_alias).all():
            GroupMembership.objects.using(db_alias).get_or_create(
                user=user,
                group=group,
                defaults={'role': viewer_role},
            )


class Migration(migrations.Migration):

    dependencies = [
        ('access', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # 1. Create GroupMembership table
        migrations.CreateModel(
            name='GroupMembership',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('group', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='memberships', to='access.accessgroup')),
                ('role', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='group_memberships', to='access.accessrole')),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='group_memberships', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Group Membership',
                'verbose_name_plural': 'Group Memberships',
                'db_table': 'pipes_group_memberships',
                'unique_together': {('user', 'group')},
            },
        ),
        # 2. Data-migrate existing M2M rows → GroupMembership with Viewer role
        migrations.RunPython(
            _migrate_members_to_group_membership,
            reverse_code=migrations.RunPython.noop,
        ),
        # 3. Update Django state to reflect through=GroupMembership (no DB change needed
        #    since GroupMembership table was just created; the old M2M table is dropped below)
        migrations.SeparateDatabaseAndState(
            database_operations=[
                # Drop the old auto-created M2M table
                migrations.RunSQL(
                    'DROP TABLE IF EXISTS pipes_access_groups_users;',
                    reverse_sql=migrations.RunSQL.noop,
                ),
            ],
            state_operations=[
                migrations.AlterField(
                    model_name='accessgroup',
                    name='users',
                    field=models.ManyToManyField(
                        blank=True,
                        related_name='access_groups',
                        through='access.GroupMembership',
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
        # 4. Remove role field from GroupResourceBinding
        migrations.RemoveField(
            model_name='groupresourcebinding',
            name='role',
        ),
    ]
