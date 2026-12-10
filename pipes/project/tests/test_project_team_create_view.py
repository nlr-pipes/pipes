import re

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.domain.utils import downstream
from pipes.project.tests.test_project_team_update_view import make_team, valid_team_meta
from pipes.project.tests.test_project_update_view import (
    bind,
    make_entity,
    message_texts,
    stored_metadata,
    valid_project_meta,
)

User = get_user_model()


def member_post(index=0, email='ann@x.com', first='Ann', last='Lee', org='Org'):
    return {
        f'members.{index}.email': email,
        f'members.{index}.first_name': first,
        f'members.{index}.last_name': last,
        f'members.{index}.organization': org,
    }


class TeamCreateTestBase(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.project = make_entity(meta=valid_project_meta())
        self.editor = User.objects.create_user(username='ed', password='pass', email='ed@x.com')
        bind(self.editor, self.project, 'Editor', 3)
        self.url = reverse('project_team_create', args=[self.project.pk])
        self.client.force_login(self.editor)

    def post(self, name='Alpha', description='First team', members=None, **extra):
        data = {'name': name, 'description': description, 'action': 'create'}
        data.update(members if members is not None else member_post())
        data.update(extra)
        return self.client.post(self.url, data)

    def teams(self):
        return Entity.objects.filter(kind='team')


class ProjectTeamCreateAccessTest(TeamCreateTestBase):
    def test_route(self):
        self.assertEqual(self.url, f'/project/{self.project.pk}/teams/new/')

    def test_anonymous_redirects_to_login(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login', response['Location'])

    def test_viewer_and_contributor_get_403_and_create_nothing(self):
        for name, level in (('Viewer', 1), ('Contributor', 2)):
            user = User.objects.create_user(username=name.lower(), password='pass')
            bind(user, self.project, name, level)
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 403, name)
            self.assertEqual(self.post().status_code, 403, name)
        self.assertFalse(self.teams().exists())

    def test_editor_and_superuser_get_200(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)
        admin = User.objects.create_superuser(username='root', password='pass', email='r@x.com')
        self.client.force_login(admin)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_user_without_binding_gets_403(self):
        stranger = User.objects.create_user(username='nobody', password='pass')
        self.client.force_login(stranger)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_non_project_pk_is_404(self):
        run = make_entity(kind='project_run', meta={'name': 'R'})
        url = reverse('project_team_create', args=[run.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {'name': 'x'}).status_code, 404)

    def test_unknown_pk_is_404(self):
        url = reverse('project_team_create', args=[999999])
        self.assertEqual(self.client.get(url).status_code, 404)


class ProjectTeamCreateGetTest(TeamCreateTestBase):
    def test_renders_blank_form_with_a_member_template_row_and_create_button(self):
        response = self.client.get(self.url)
        body = response.content.decode()
        for name in ('name', 'description', 'members.__INDEX__.email'):
            self.assertIn(f'name="{name}"', body, name)
        self.assertRegex(body, r'<button[^>]*name="action"[^>]*value="create"')
        self.assertEqual(response.context['errors'], [])
        self.assertIn('New Team', body)
        self.assertEqual(
            response.context['cancel_url'], reverse('project_team_list', args=[self.project.pk])
        )

    def test_create_button_is_disabled_on_submit(self):
        body = self.client.get(self.url).content.decode()
        self.assertIn('data-disable-on-submit', body)
        self.assertIn("addEventListener('submit'", body)
        self.assertIn('.disabled = true', body)

    def test_gsc_breadcrumbs_use_the_plural_team_label(self):
        project = make_entity(family='gsc', meta=valid_project_meta(name='IP'))
        bind(self.editor, project, 'Editor', 3)
        response = self.client.get(reverse('project_team_create', args=[project.pk]))
        self.assertEqual(response.status_code, 200)
        crumbs = response.context['breadcrumbs']
        self.assertEqual(crumbs[-2], ('Teams', reverse('project_team_list', args=[project.pk])))
        self.assertEqual(crumbs[-1], ('New Team', None))

    def test_breadcrumbs(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['breadcrumbs'], [
            ('Project Space', reverse('project_space')),
            ('Projects', reverse('project_list')),
            (f'Project [{self.project.name}]', reverse('project_overview', args=[self.project.pk])),
            ('Teams', reverse('project_team_list', args=[self.project.pk])),
            ('New Team', None),
        ])

    def test_sidebar_is_the_project_and_highlights_teams(self):
        response = self.client.get(self.url)
        body = response.content.decode()
        self.assertEqual(response.context['entity'], self.project)
        teams_link = re.search(
            rf'<a href="/project/{self.project.pk}/teams/" class="nav-link ([^"]*)"', body
        )
        self.assertIsNotNone(teams_link)
        self.assertIn('active', teams_link.group(1))

    def test_get_creates_nothing(self):
        self.client.get(self.url)
        self.assertFalse(self.teams().exists())


class ProjectTeamCreatePostTest(TeamCreateTestBase):
    def test_valid_post_creates_the_team_and_redirects_to_its_detail(self):
        response = self.post()
        team = self.teams().get()
        self.assertRedirects(
            response,
            reverse('project_team_detail', args=[self.project.pk, team.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual((team.family, team.kind, team.name), ('default', 'team', 'Alpha'))
        self.assertEqual(team.created_by, self.editor)
        expected = {
            'name': 'Alpha',
            'description': 'First team',
            'members': [{
                'email': 'ann@x.com', 'first_name': 'Ann', 'last_name': 'Lee',
                'organization': 'Org',
            }],
        }
        self.assertEqual(stored_metadata(team), expected)
        version = EntityVersion.objects.get(entity=team)
        self.assertEqual((version.version, version.is_current), (1, True))
        rel = EntityRelationship.objects.get(target=team)
        self.assertEqual((rel.source, rel.label), (self.project, '_contains'))
        self.assertIn('Team "Alpha" created.', message_texts(response))

    def test_no_affiliated_links_even_when_a_model_names_the_team(self):
        model = make_entity(kind='model', meta={'name': 'M', 'modeling_team': 'Alpha'})
        EntityRelationship.objects.create(source=self.project, target=model, label='requires')
        self.post()
        team = self.teams().get()
        self.assertFalse(EntityRelationship.objects.filter(label='affiliated').exists())
        self.assertFalse(EntityRelationship.objects.filter(source=team).exists())

    def test_name_is_stored_trimmed(self):
        self.post(name='  Alpha  ')
        team = self.teams().get()
        self.assertEqual(team.name, 'Alpha')
        self.assertEqual(stored_metadata(team)['name'], 'Alpha')

    def test_duplicate_names_are_refused_and_keep_attempted_values(self):
        make_team(self.project, valid_team_meta(name='Alpha'))
        for attempt in ('Alpha', 'ALPHA', '  alpha '):
            response = self.post(name=attempt, description='Mine')
            self.assertEqual(response.status_code, 200, attempt)
            self.assertTrue(response.context['errors'], attempt)
            self.assertIn('already exists', response.context['errors'][0])
            body = response.content.decode()
            self.assertIn('Mine', body)
            self.assertIn('ann@x.com', body)
        self.assertEqual(self.teams().count(), 1)

    def test_blank_name_is_refused(self):
        response = self.post(name='   ')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['errors'])
        self.assertFalse(self.teams().exists())

    def test_invalid_member_email_is_refused_and_the_member_row_is_kept(self):
        response = self.post(members=member_post(email='not-an-email', first='Zed'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['errors'])
        body = response.content.decode()
        self.assertIn('not-an-email', body)
        self.assertIn('Zed', body)
        self.assertFalse(self.teams().exists())

    def test_blank_member_rows_are_ignored(self):
        members = member_post(0)
        members.update(member_post(1, email='', first='', last='', org=''))
        self.post(members=members)
        self.assertEqual(len(stored_metadata(self.teams().get())['members']), 1)

    def test_a_team_without_members_is_created(self):
        self.post(members={})
        self.assertEqual(stored_metadata(self.teams().get()).get('members', []), [])

    def test_name_over_255_characters_is_refused(self):
        response = self.post(name='x' * 256)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['errors'])
        self.assertFalse(self.teams().exists())

    def test_posted_underscore_keys_are_dropped(self):
        self.post(_entity_pk='123')
        self.assertNotIn('_entity_pk', stored_metadata(self.teams().get()))

    def test_any_action_value_creates(self):
        self.post(action='whatever')
        self.assertEqual(self.teams().count(), 1)

    def test_created_team_is_in_the_list_and_downstream(self):
        self.post()
        team = self.teams().get()
        self.assertIn(team.pk, downstream(self.project).values_list('pk', flat=True))
        response = self.client.get(reverse('project_team_list', args=[self.project.pk]))
        self.assertEqual([t['name'] for t in response.context['teams']], ['Alpha'])

    def test_gsc_project_creates_an_gsc_team(self):
        project = make_entity(family='gsc', meta=valid_project_meta(name='IP'))
        bind(self.editor, project, 'Editor', 3)
        url = reverse('project_team_create', args=[project.pk])
        data = {'name': 'IT', 'action': 'create'}
        response = self.client.post(url, data)
        team = self.teams().get()
        self.assertEqual((team.family, team.name), ('gsc', 'IT'))
        self.assertRedirects(
            response,
            reverse('project_team_detail', args=[project.pk, team.pk]),
            fetch_redirect_response=False,
        )
