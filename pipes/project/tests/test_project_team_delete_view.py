from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.project.tests.test_project_team_update_view import make_team, valid_team_meta
from pipes.project.tests.test_project_update_view import (
    bind,
    make_entity,
    message_texts,
    valid_project_meta,
)

User = get_user_model()

BLOCK_MESSAGE = 'Remove all members before deleting the team attached to the project.'


class TeamDeleteTestBase(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.project = make_entity(meta=valid_project_meta())
        self.team = make_team(self.project, valid_team_meta(members=[]))
        self.url = reverse('project_team_delete', args=[self.project.pk, self.team.pk])
        self.admin = self.user_with_role('adm', 'Admin', 5)

    def user_with_role(self, username, role_name, level):
        user = User.objects.create_user(username=username, password='pass', email=f'{username}@x.com')
        bind(user, self.project, role_name, level)
        return user

    def team_gone(self):
        return not Entity.objects.filter(pk=self.team.pk).exists()


class ProjectTeamDeleteAccessTest(TeamDeleteTestBase):
    def test_route(self):
        self.assertEqual(self.url, f'/project/{self.project.pk}/teams/{self.team.pk}/delete/')

    def test_anonymous_redirects_to_login(self):
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response.url)
        self.assertFalse(self.team_gone())

    def test_get_is_405(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertFalse(self.team_gone())

    def test_levels_below_admin_get_403_and_nothing_deleted(self):
        for name, level in [('Viewer', 1), ('Contributor', 2), ('Editor', 3)]:
            user = self.user_with_role(f'u_{name}', name, level)
            self.client.force_login(user)
            response = self.client.post(self.url)
            self.assertEqual(response.status_code, 403, name)
            self.assertFalse(self.team_gone(), name)

    def test_unbound_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.force_login(other)
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.assertFalse(self.team_gone())

    def test_superuser_can_delete(self):
        su = User.objects.create_superuser(username='su', password='pass', email='su@x.com')
        self.client.force_login(su)
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(self.team_gone())


class ProjectTeamDeleteTest(TeamDeleteTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)
        self.run = make_entity(kind='project_run', meta={'name': 'Run 1'})
        EntityRelationship.objects.create(source=self.project, target=self.run, label='runs')
        self.model = make_entity(kind='model', meta={'name': 'Solar'})
        EntityRelationship.objects.create(source=self.run, target=self.model, label='requires')
        EntityRelationship.objects.create(source=self.team, target=self.model, label='affiliated')
        self.sibling = make_team(self.project, valid_team_meta(name='Sibling', members=[]))

    def test_admin_deletes_team_and_its_relationships_only(self):
        response = self.client.post(self.url)
        self.assertRedirects(
            response,
            reverse('project_team_list', args=[self.project.pk]),
            fetch_redirect_response=False,
        )
        self.assertTrue(self.team_gone())
        self.assertFalse(
            EntityRelationship.objects.filter(source=self.team).exists()
            or EntityRelationship.objects.filter(target=self.team).exists()
        )
        # affiliated model survives with its own relationship to its run
        self.assertTrue(Entity.objects.filter(pk=self.model.pk).exists())
        self.assertTrue(EntityVersion.objects.filter(entity=self.model).exists())
        self.assertTrue(
            EntityRelationship.objects.filter(source=self.run, target=self.model, label='requires').exists()
        )
        # project, run and sibling team untouched
        self.assertTrue(Entity.objects.filter(pk=self.project.pk).exists())
        self.assertTrue(Entity.objects.filter(pk=self.run.pk).exists())
        self.assertTrue(Entity.objects.filter(pk=self.sibling.pk).exists())
        self.assertTrue(
            EntityRelationship.objects.filter(
                source=self.project, target=self.sibling, label='_contains'
            ).exists()
        )
        self.assertTrue(
            EntityRelationship.objects.filter(
                source=self.project, target=self.run, label='runs'
            ).exists()
        )

    def test_success_message_names_team(self):
        response = self.client.post(self.url)
        self.assertIn('Team "Alpha" deleted.', message_texts(response))

    def test_empty_missing_and_none_members_count_as_no_members(self):
        for index, members_meta in enumerate([
            {'name': 'T', 'members': []},
            {'name': 'T'},
            {'name': 'T', 'members': None},
        ]):
            team = make_team(self.project, members_meta)
            url = reverse('project_team_delete', args=[self.project.pk, team.pk])
            response = self.client.post(url)
            self.assertEqual(response.status_code, 302, index)
            self.assertFalse(Entity.objects.filter(pk=team.pk).exists(), index)

    def test_team_with_members_is_blocked(self):
        team = make_team(self.project, valid_team_meta())
        EntityRelationship.objects.create(source=team, target=self.model, label='affiliated')
        url = reverse('project_team_delete', args=[self.project.pk, team.pk])
        response = self.client.post(url)
        self.assertRedirects(
            response,
            reverse('project_team_detail', args=[self.project.pk, team.pk]),
            fetch_redirect_response=False,
        )
        self.assertIn(BLOCK_MESSAGE, message_texts(response))
        followed = self.client.post(url, follow=True)
        self.assertContains(followed, 'alert-danger')
        self.assertContains(followed, BLOCK_MESSAGE)
        self.assertTrue(Entity.objects.filter(pk=team.pk).exists())
        self.assertTrue(
            EntityRelationship.objects.filter(source=team, target=self.model, label='affiliated').exists()
        )
        self.assertTrue(
            EntityRelationship.objects.filter(source=self.project, target=team, label='_contains').exists()
        )

    def test_wrong_project_pk_is_404(self):
        other = make_entity(meta=valid_project_meta())
        bind(self.admin, other, 'Admin', 5)
        url = reverse('project_team_delete', args=[other.pk, self.team.pk])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertFalse(self.team_gone())

    def test_non_project_pk_is_404(self):
        url = reverse('project_team_delete', args=[self.run.pk, self.team.pk])
        self.assertEqual(self.client.post(url).status_code, 404)

    def test_non_team_pk_is_404(self):
        url = reverse('project_team_delete', args=[self.project.pk, self.model.pk])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertTrue(Entity.objects.filter(pk=self.model.pk).exists())

    def test_config_record_survives_and_loses_team(self):
        record = ConfigRecord.objects.create(family='default', name='cfg', format='TOML', data='')
        record.entities.add(self.team, self.sibling)
        self.client.post(self.url)
        record.refresh_from_db()
        self.assertEqual(list(record.entities.values_list('pk', flat=True)), [self.sibling.pk])
