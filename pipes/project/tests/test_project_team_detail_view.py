from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.domain.models import Entity, EntityVersion, EntityRelationship


def make_project(user=None):
    e = Entity.objects.create(family='default', kind='project', name='proj1', created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': 'Hydrogen Analysis', 'title': '', 'description': 'A project',
            'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'organization': 'Org'},
            'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
        },
    )
    return e


def make_team(name, members=None, description='', user=None):
    e = Entity.objects.create(family='default', kind='team', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'description': description, 'members': members or []},
    )
    return e


def make_model_entity(name, user=None):
    e = Entity.objects.create(family='default', kind='model', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'description': ''},
    )
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectTeamDetailViewTest(TestCase):

    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.viewer_role
        )
        self.team = make_team(
            'Alpha Team',
            description='Alpha description',
            members=[{'email': 'x@y.com', 'first_name': 'X', 'last_name': 'Y', 'organization': 'Org'}],
        )
        EntityRelationship.objects.create(source=self.project, target=self.team, label='_contains')
        self.url = reverse('project_team_detail', kwargs={
            'project_pk': self.project.pk,
            'team_pk': self.team.pk,
        })
        self.client.force_login(self.user)

    def test_returns_200(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_context_has_project_and_team(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['entity'].pk, self.project.pk)
        self.assertEqual(response.context['team_entity'].pk, self.team.pk)

    def test_context_has_metadata(self):
        response = self.client.get(self.url)
        meta = response.context['team_meta']
        self.assertEqual(meta['name'], 'Alpha Team')
        self.assertEqual(meta['description'], 'Alpha description')
        self.assertEqual(len(meta['members']), 1)

    def test_context_has_affiliated_models(self):
        model = make_model_entity('SolarModel')
        EntityRelationship.objects.create(source=self.team, target=model, label='affiliated')
        response = self.client.get(self.url)
        self.assertEqual(len(response.context['affiliated_models']), 1)
        self.assertEqual(list(response.context['affiliated_models'])[0].name, 'SolarModel')

    def test_team_not_under_project_returns_404(self):
        other_project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=other_project.pk, role=self.viewer_role
        )
        url = reverse('project_team_detail', kwargs={
            'project_pk': other_project.pk,
            'team_pk': self.team.pk,
        })
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_unauthorized_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.force_login(other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_no_affiliated_models_returns_empty(self):
        response = self.client.get(self.url)
        self.assertEqual(list(response.context['affiliated_models']), [])


class ProjectTeamDetailActionsTest(TestCase):
    def setUp(self):
        self.project = make_project()
        self.team = make_team('Alpha Team')  # no members
        EntityRelationship.objects.create(source=self.project, target=self.team, label='_contains')
        self.url = reverse('project_team_detail', args=[self.project.pk, self.team.pk])
        self.update_url = reverse('project_team_update', args=[self.project.pk, self.team.pk])
        self.delete_url = reverse('project_team_delete', args=[self.project.pk, self.team.pk])
        self.block = 'Remove all members before deleting the team attached to the project.'

    def login(self, role_name, level):
        user = User.objects.create_user(username=f'u_{role_name}', password='pass')
        role = make_role(role_name, level)
        UserResourceBinding.objects.create(
            user=user, content_type=ContentType.objects.get_for_model(Entity),
            object_id=self.project.pk, role=role,
        )
        self.client.force_login(user)

    def add_member(self):
        version = self.team.current_version
        version.metadata = {
            'name': 'Alpha Team', 'description': '',
            'members': [{'email': 'x@y.com', 'first_name': 'X', 'last_name': 'Y', 'organization': 'Org'}],
        }
        version.save()

    def test_viewer_and_contributor_see_no_actions(self):
        for name, level in [('Viewer', 1), ('Contributor', 2)]:
            self.login(name, level)
            response = self.client.get(self.url)
            self.assertNotContains(response, 'Actions', msg_prefix=name)
            self.assertNotContains(response, self.update_url, msg_prefix=name)
            self.assertNotContains(response, 'deleteTeamModal', msg_prefix=name)

    def test_editor_sees_edit_but_not_delete(self):
        self.login('Editor', 3)
        response = self.client.get(self.url)
        self.assertContains(response, 'Actions')
        self.assertContains(response, f'href="{self.update_url}"')
        self.assertNotContains(response, 'deleteTeamModal')
        self.assertNotContains(response, self.delete_url)
        self.assertTrue(response.context['is_editor'])
        self.assertFalse(response.context['is_admin'])

    def test_admin_sees_delete_and_modal(self):
        self.login('Admin', 5)
        response = self.client.get(self.url)
        self.assertContains(response, f'href="{self.update_url}"')
        self.assertContains(response, 'Danger Zone')
        self.assertContains(response, 'data-bs-target="#deleteTeamModal"')
        self.assertContains(response, 'id="deleteTeamModal"')
        self.assertContains(response, 'modal-dialog-centered')
        self.assertTrue(response.context['is_admin'])
        self.assertFalse(response.context['has_members'])
        self.assertEqual(response.context['member_count'], 0)

    def test_modal_with_members_blocks_deletion(self):
        self.add_member()
        self.login('Admin', 5)
        response = self.client.get(self.url)
        html = response.content.decode()
        modal = html[html.index('id="deleteTeamModal"'):]
        modal = modal[:modal.index('id="team-members-heading"')]
        self.assertIn(self.block, modal)
        self.assertIn('data-bs-dismiss', modal)
        self.assertNotIn(self.delete_url, html)
        self.assertNotIn('btn-danger', modal)
        self.assertNotIn('<form', modal)
        self.assertIn(f'href="{self.update_url}"', modal)
        self.assertIn('Edit Team', modal)
        self.assertTrue(response.context['has_members'])
        self.assertEqual(response.context['member_count'], 1)

    def test_modal_without_members_has_delete_form(self):
        model = make_model_entity('SolarModel')
        EntityRelationship.objects.create(source=self.team, target=model, label='affiliated')
        self.login('Admin', 5)
        response = self.client.get(self.url)
        html = response.content.decode()
        modal = html[html.index('id="deleteTeamModal"'):]
        modal = modal[:modal.index('id="team-members-heading"')]
        self.assertNotIn(self.block, html)
        self.assertIn(f'action="{self.delete_url}"', modal)
        self.assertIn('csrfmiddlewaretoken', modal)
        self.assertIn('btn btn-danger', modal)
        self.assertIn('Alpha Team', modal)
        self.assertIn('SolarModel', modal)
        self.assertNotIn('No affiliated models.', modal)

    def test_modal_without_members_or_models(self):
        self.login('Admin', 5)
        html = self.client.get(self.url).content.decode()
        modal = html[html.index('id="deleteTeamModal"'):]
        modal = modal[:modal.index('id="team-members-heading"')]
        self.assertIn('No affiliated models.', modal)
