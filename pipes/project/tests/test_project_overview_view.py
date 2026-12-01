from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity, EntityVersion, EntityRelationship


def make_entity(user=None):
    e = Entity.objects.create(family='default', kind='project', name='Test', created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': 'Test', 'title': 'Test Title',
            'owner': {'first_name': 'Alice', 'last_name': 'Smith', 'email': 'a@b.com'},
            'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
        },
    )
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectOverviewViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.entity = make_entity(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.entity.pk, role=self.admin_role
        )
        self.url = reverse('project_overview', kwargs={'pk': self.entity.pk})
        self.client.force_login(self.user)

    def test_returns_200(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_is_admin_true_for_admin_user(self):
        response = self.client.get(self.url)
        self.assertTrue(response.context['is_admin'])

    def test_is_admin_false_for_viewer(self):
        viewer = User.objects.create_user(username='viewer', password='pass')
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.entity.pk, role=self.viewer_role
        )
        self.client.force_login(viewer)
        response = self.client.get(self.url)
        self.assertFalse(response.context['is_admin'])

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_unauthorized_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.force_login(other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_collaborator_rows_include_group_members(self):
        group = AccessGroup.objects.create(name='Beta')
        member = User.objects.create_user(username='member', password='pass')
        GroupMembership.objects.create(user=member, group=group, role=self.viewer_role)
        ct = ContentType.objects.get_for_model(Entity)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=self.entity.pk)
        response = self.client.get(self.url)
        emails = [row['user'].email for row in response.context['collaborator_rows']]
        self.assertIn(member.email, emails)

    def _make_run(self, name, scheduled_start='2024-02-01', scheduled_end='2024-06-30'):
        run = Entity.objects.create(
            family='default', kind='project_run', name=name, created_by=self.user
        )
        EntityVersion.objects.create(
            entity=run, version=1, is_current=True,
            metadata={
                'name': name,
                'description': f'Description of {name}',
                'scheduled_start': scheduled_start,
                'scheduled_end': scheduled_end,
            },
        )
        EntityRelationship.objects.create(
            source=self.entity, target=run, label='runs', created_by=self.user
        )
        return run

    def _make_model(self, name, run_entity):
        model = Entity.objects.create(
            family='default', kind='model', name=name, created_by=self.user
        )
        EntityVersion.objects.create(
            entity=model, version=1, is_current=True,
            metadata={'name': name, 'description': '', 'type': 'Capacity Expansion',
                      'modeling_team': 'team1', 'scheduled_start': '2024-02-01',
                      'scheduled_end': '2024-05-31'},
        )
        EntityRelationship.objects.create(
            source=run_entity, target=model, label='requires', created_by=self.user
        )
        return model

    def test_overview_admin_gets_descendants_by_kind(self):
        from django.core.management import call_command
        call_command('sync_families', verbosity=0)
        run = self._make_run('run_1')
        self._make_model('reeds', run)
        response = self.client.get(self.url)
        self.assertIn('descendants_by_kind', response.context)
        dby_kind = response.context['descendants_by_kind']
        self.assertIn('Project Runs', dby_kind)
        self.assertEqual(len(dby_kind['Project Runs']), 1)
        self.assertEqual(dby_kind['Project Runs'][0]['name'], 'run_1')

    def test_overview_viewer_has_no_descendants_by_kind(self):
        viewer = User.objects.create_user(username='viewer2', password='pass')
        ct = ContentType.objects.get_for_model(Entity)
        from pipes.access.models import AccessRole, UserResourceBinding
        viewer_role, _ = AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.entity.pk, role=viewer_role
        )
        self.client.force_login(viewer)
        response = self.client.get(self.url)
        self.assertNotIn('descendants_by_kind', response.context)


class ProjectOverviewUpdateEntryPointTest(TestCase):
    """The Actions menu exposes Update to Editors and Delete only to Admins."""

    def setUp(self):
        self.roles = {
            'Viewer': make_role('Viewer', 1),
            'Contributor': make_role('Contributor', 2),
            'Editor': make_role('Editor', 3),
            'Admin': make_role('Admin', 5),
        }
        self.owner = User.objects.create_user(username='owner', password='pass')
        self.entity = make_entity(self.owner)
        self.url = reverse('project_overview', kwargs={'pk': self.entity.pk})
        self.update_href = f'href="/project/{self.entity.pk}/update/"'

    def _get_as(self, role_name):
        user = User.objects.create_user(username=f'user_{role_name.lower()}', password='pass')
        UserResourceBinding.objects.create(
            user=user, content_type=ContentType.objects.get_for_model(Entity),
            object_id=self.entity.pk, role=self.roles[role_name],
        )
        self.client.force_login(user)
        return self.client.get(self.url)

    def test_editor_sees_enabled_update_link(self):
        response = self._get_as('Editor')
        self.assertContains(response, self.update_href)
        self.assertNotContains(response, 'coming soon')

    def test_editor_does_not_see_delete(self):
        response = self._get_as('Editor')
        self.assertNotContains(response, 'deleteProjectModal')
        self.assertNotContains(response, 'Danger Zone')

    def test_viewer_and_contributor_see_no_actions_menu_update_link(self):
        for role_name in ('Viewer', 'Contributor'):
            with self.subTest(role=role_name):
                response = self._get_as(role_name)
                self.assertNotContains(response, self.update_href)
                self.assertNotContains(response, 'deleteProjectModal')
                self.client.logout()
                User.objects.filter(username=f'user_{role_name.lower()}').delete()

    def test_admin_sees_update_and_delete(self):
        response = self._get_as('Admin')
        self.assertContains(response, self.update_href)
        self.assertContains(response, 'data-bs-target="#deleteProjectModal"')
        self.assertContains(response, 'Danger Zone')


class ProjectOverviewRecordLogTest(TestCase):
    """The right column has one Record Log card combining sources and record audit."""

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.creator = User.objects.create_user(
            username='creator', password='pass', email='c@x.com',
            first_name='Carol', last_name='Creator',
        )
        self.entity = make_entity(self.creator)
        self.entity_ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.creator, content_type=self.entity_ct,
            object_id=self.entity.pk, role=self.admin_role,
        )
        self.url = reverse('project_overview', kwargs={'pk': self.entity.pk})
        self.client.force_login(self.creator)

    def _config(self, name='my-source', **kwargs):
        return ConfigRecord.objects.create(
            family='default', name=name, format='TOML', data='x=1',
            anchor=self.entity, created_by=self.creator, **kwargs,
        )

    def _grant_config(self, user, cfg, role):
        UserResourceBinding.objects.create(
            user=user, content_type=ContentType.objects.get_for_model(ConfigRecord),
            object_id=cfg.pk, role=role,
        )

    def test_one_record_log_card_replaces_sources_and_record_info(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'Record Log')
        self.assertContains(response, 'fa-circle-info')
        self.assertNotContains(response, 'Record Info')
        self.assertNotContains(response, '>Sources<')
        self.assertNotContains(response, 'fa-file-import')

    def test_created_by_shows_creator_name_and_localized_time(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'Created by')
        self.assertContains(response, 'Carol Creator')
        self.assertContains(response, '<time data-localize="datetime"')

    def test_updated_by_shows_updater_name(self):
        updater = User.objects.create_user(
            username='upd', password='pass', email='u@x.com',
            first_name='Una', last_name='Updater',
        )
        EntityVersion.objects.filter(entity=self.entity).update(updated_by=updater)
        response = self.client.get(self.url)
        self.assertContains(response, 'Updated by')
        self.assertContains(response, 'Una Updater')

    def test_updated_by_unknown_user_when_unset(self):
        response = self.client.get(self.url)
        self.assertContains(response, 'Updated by')
        self.assertContains(response, 'unknown user')

    def _viewer(self):
        viewer = User.objects.create_user(username='rl_viewer', password='pass', email='rv@x.com')
        UserResourceBinding.objects.create(
            user=viewer, content_type=self.entity_ct,
            object_id=self.entity.pk, role=self.viewer_role,
        )
        return viewer

    def test_source_config_is_a_link_for_user_with_role_on_config(self):
        cfg = self._config(context_kind='project')
        viewer = self._viewer()
        self._grant_config(viewer, cfg, self.viewer_role)
        self.client.force_login(viewer)
        response = self.client.get(self.url)
        href = reverse('myproject_config_record_update', kwargs={'pk': cfg.pk}) + '?kind=project'
        self.assertContains(response, f'<a href="{href}">my-source</a>', html=False)
        self.assertContains(response, 'Ingested by')
        self.assertContains(response, 'Ingested at')
        self.assertContains(response, '(TOML)')

    def test_source_config_is_plain_text_without_role_on_config(self):
        cfg = self._config()
        self.client.force_login(self._viewer())
        response = self.client.get(self.url)
        self.assertContains(response, 'my-source')
        self.assertNotContains(
            response, reverse('myproject_config_record_update', kwargs={'pk': cfg.pk})
        )

    def test_source_status_badge(self):
        self._config(status='SUBMITTED')
        response = self.client.get(self.url)
        self.assertContains(response, 'Submitted')

    def test_no_ingested_block_without_sources(self):
        response = self.client.get(self.url)
        self.assertNotContains(response, 'Ingested by')


class ProjectOverviewHasNoRunCreateMenuTest(TestCase):
    """Creating a run happens on the runs list page, not on the overview."""

    def test_editor_overview_has_no_run_create_link(self):
        editor_role = make_role('Editor', 3)
        user = User.objects.create_user(username='ed_no_run_menu', password='pass')
        entity = make_entity(user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=user, content_type=ct, object_id=entity.pk, role=editor_role
        )
        self.client.force_login(user)
        response = self.client.get(reverse('project_overview', kwargs={'pk': entity.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, f'anchor={entity.pk}&kind=project_run')
        self.assertNotContains(response, 'fa-plus')
