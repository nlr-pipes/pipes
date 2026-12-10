import json
import re

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from pipes.domain.helpers.entity_form import build_entity_form_fields
from pipes.domain.helpers.entity_update import metadata_fingerprint, plan_hash, plan_update
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.domain.tests.form_helpers import post_from_fields
from pipes.family.contrib.default.schemas.team import TeamSchema
from pipes.project.tests.test_project_update_view import (
    bind,
    make_entity,
    message_texts,
    stored_metadata,
    valid_project_meta,
)

User = get_user_model()

STALE_MESSAGE = 'This team changed since you opened it. Reload and try again.'


def valid_team_meta(**over):
    meta = {
        'name': 'Alpha',
        'description': 'First team',
        'members': [
            {
                'email': 'ann@x.com',
                'first_name': 'Ann',
                'last_name': 'Lee',
                'organization': 'Org',
            },
        ],
    }
    meta.update(over)
    return meta


def make_team(project, meta=None, family='default'):
    team = make_entity(family=family, kind='team', meta=valid_team_meta() if meta is None else meta)
    EntityRelationship.objects.create(source=project, target=team, label='_contains')
    return team


class TeamUpdateTestBase(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.project = make_entity(meta=valid_project_meta())
        self.meta = valid_team_meta()
        self.team = make_team(self.project, self.meta)
        # Collaborators are bound to the PROJECT; the team has no bindings of its own.
        self.editor = User.objects.create_user(username='ed', password='pass', email='ed@x.com')
        bind(self.editor, self.project, 'Editor', 3)
        self.url = reverse('project_team_update', args=[self.project.pk, self.team.pk])
        self.client.force_login(self.editor)

    def form_post(self, meta=None, extra=None, **overrides):
        meta = self.meta if meta is None else meta
        data = post_from_fields(build_entity_form_fields(meta, TeamSchema))
        data['fingerprint'] = metadata_fingerprint(meta)
        data['action'] = 'review'
        data.update(overrides)
        data.update(extra or {})
        return data

    def review_response(self, **overrides):
        return self.client.post(self.url, self.form_post(**overrides))

    def apply_post(self, proposed_json, meta=None, confirm=False):
        meta = self.meta if meta is None else meta
        data = {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(meta),
            'proposed_json': proposed_json,
        }
        if confirm:
            data['confirm_warnings'] = 'on'
            # The tick belongs to the reviewed plan: carry its hash as the review page does.
            data['plan_hash'] = plan_hash(plan_update(self.team, json.loads(proposed_json)))
        return self.client.post(self.url, data)


class ProjectTeamUpdateAccessTest(TeamUpdateTestBase):
    def test_route(self):
        self.assertEqual(self.url, f'/project/{self.project.pk}/teams/{self.team.pk}/update/')

    def test_anonymous_redirects_to_login(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login', response['Location'])

    def test_viewer_and_contributor_on_the_project_get_403(self):
        for name, level in (('Viewer', 1), ('Contributor', 2)):
            user = User.objects.create_user(username=name.lower(), password='pass')
            bind(user, self.project, name, level)
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 403, name)
            self.assertEqual(self.client.post(self.url, {}).status_code, 403, name)

    def test_project_editor_and_superuser_get_200(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)
        admin = User.objects.create_superuser(username='root', password='pass', email='r@x.com')
        self.client.force_login(admin)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_user_with_no_binding_gets_403(self):
        stranger = User.objects.create_user(username='nobody', password='pass')
        self.client.force_login(stranger)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_team_of_another_project_is_404(self):
        other = make_entity(meta=valid_project_meta(name='Other'))
        bind(self.editor, other, 'Editor', 3)
        url = reverse('project_team_update', args=[other.pk, self.team.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {}).status_code, 404)

    def test_non_team_entity_is_404(self):
        run = make_entity(kind='project_run', meta={'name': 'R'})
        EntityRelationship.objects.create(source=self.project, target=run, label='runs')
        url = reverse('project_team_update', args=[self.project.pk, run.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_non_project_in_project_slot_is_404(self):
        url = reverse('project_team_update', args=[self.team.pk, self.team.pk])
        self.assertEqual(self.client.get(url).status_code, 404)


class ProjectTeamUpdateGetTest(TeamUpdateTestBase):
    def test_get_renders_the_team_fields_and_a_blank_member_row(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertEqual(len(response.context['fields']), len(TeamSchema.model_fields))
        body = response.content.decode()
        for name in ('name', 'description', 'members.0.email', 'members.__INDEX__.email'):
            self.assertIn(f'name="{name}"', body, name)

    def test_get_shows_the_team_name_and_cancel_goes_to_the_team(self):
        response = self.client.get(self.url)
        body = response.content.decode()
        self.assertIn('Alpha', body)
        self.assertEqual(
            response.context['cancel_url'],
            reverse('project_team_detail', args=[self.project.pk, self.team.pk]),
        )

    def test_breadcrumbs(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['breadcrumbs'], [
            ('Project Space', reverse('project_space')),
            ('Projects', reverse('project_list')),
            (f'Project [{self.project.name}]', reverse('project_overview', args=[self.project.pk])),
            ('Teams', reverse('project_team_list', args=[self.project.pk])),
            (
                f'Team [{self.team.name}]',
                reverse('project_team_detail', args=[self.project.pk, self.team.pk]),
            ),
            ('Update', None),
        ])

    def test_sidebar_uses_the_project_and_highlights_teams(self):
        response = self.client.get(self.url)
        body = response.content.decode()
        self.assertEqual(response.context['sidebar_entity'], self.project)
        self.assertNotIn(f'/project/{self.team.pk}/', body)
        teams_link = re.search(
            rf'<a href="/project/{self.project.pk}/teams/" class="nav-link ([^"]*)"', body
        )
        self.assertIsNotNone(teams_link)
        self.assertIn('active', teams_link.group(1))
        overview_link = re.search(
            rf'<a href="/project/{self.project.pk}/overview/" class="nav-link ([^"]*)"', body
        )
        self.assertNotIn('active', overview_link.group(1))


class ProjectTeamUpdateReviewTest(TeamUpdateTestBase):
    def test_untouched_review_changes_nothing(self):
        response = self.review_response()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertIn('No changes to apply.', message_texts(response))
        self.assertEqual(stored_metadata(self.team), self.meta)

    def test_edit_description_and_add_a_member(self):
        extra = {
            'members.1.email': 'bo@x.com',
            'members.1.first_name': 'Bo',
            'members.1.last_name': 'Ng',
            'members.1.organization': 'Org2',
        }
        review = self.client.post(
            self.url, self.form_post(description='Second description', extra=extra)
        )
        self.assertEqual(review.status_code, 200)
        self.assertEqual(review.context['mode'], 'review')
        fields = {row['field'] for row in review.context['plan']['change_summary']}
        self.assertTrue({'description', 'members'} <= fields, fields)
        self.assertEqual(stored_metadata(self.team), self.meta)

        proposed_json = review.context['proposed_json']
        proposed = json.loads(proposed_json)
        self.assertEqual(proposed['description'], 'Second description')
        self.assertEqual(len(proposed['members']), 2)
        self.assertEqual(proposed['members'][1]['email'], 'bo@x.com')

        response = self.apply_post(proposed_json)
        self.assertRedirects(
            response,
            reverse('project_team_detail', args=[self.project.pk, self.team.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(stored_metadata(self.team), proposed)
        version = EntityVersion.objects.get(entity=self.team, is_current=True)
        self.assertEqual(version.updated_by, self.editor)
        self.assertIn('Team "Alpha" updated.', message_texts(response))

    def test_rename_to_an_existing_team_name_is_refused(self):
        make_team(self.project, valid_team_meta(name='Beta', members=[]))
        for attempted in ('Beta', 'bEtA'):
            response = self.review_response(name=attempted)
            self.assertEqual(response.status_code, 200, attempted)
            self.assertEqual(response.context['mode'], 'edit', attempted)
            self.assertTrue(
                any('already exists' in error for error in response.context['errors']), attempted
            )
            self.assertContains(response, f'value="{attempted}"')
            self.assertEqual(stored_metadata(self.team), self.meta, attempted)

    def test_rename_to_a_unique_name_stores_the_trimmed_name(self):
        review = self.review_response(name='  Gamma  ')
        self.assertEqual(review.context['mode'], 'review')
        self.apply_post(review.context['proposed_json'])
        self.assertEqual(stored_metadata(self.team)['name'], 'Gamma')
        self.team.refresh_from_db()
        self.assertEqual(self.team.name, 'Gamma')

    def test_unchanged_name_is_editable_while_the_project_holds_case_duplicates(self):
        make_team(self.project, valid_team_meta(name='alpha', members=[]))
        review = self.review_response(description='Edited')
        self.assertEqual(review.status_code, 200)
        self.assertEqual(review.context['mode'], 'review')
        self.apply_post(review.context['proposed_json'])
        self.assertEqual(stored_metadata(self.team)['description'], 'Edited')

    def test_rename_warns_per_affiliated_model_naming_the_team_and_still_applies(self):
        run = make_entity(kind='project_run', meta={'name': 'R'})
        EntityRelationship.objects.create(source=self.project, target=run, label='runs')
        matching = []
        for name in ('M1', 'M2'):
            model = make_entity(kind='model', meta={'name': name, 'modeling_team': 'Alpha'})
            EntityRelationship.objects.create(source=run, target=model, label='requires')
            EntityRelationship.objects.create(source=self.team, target=model, label='affiliated')
            matching.append(model.pk)
        other = make_entity(kind='model', meta={'name': 'M3', 'modeling_team': 'Elsewhere'})
        EntityRelationship.objects.create(source=run, target=other, label='requires')
        EntityRelationship.objects.create(source=self.team, target=other, label='affiliated')

        review = self.review_response(name='Renamed')
        self.assertEqual(review.context['mode'], 'review')
        impacts = review.context['plan']['impacts']
        self.assertEqual(sorted(i['entity_id'] for i in impacts), sorted(matching))
        self.assertTrue(all(i['impact'] == 'warning' for i in impacts))
        self.assertTrue(review.context['can_apply'])
        self.assertTrue(review.context['needs_confirm'])
        self.assertContains(review, 'name="confirm_warnings"')

        # The warnings must be confirmed: an unconfirmed apply writes nothing.
        refused = self.apply_post(review.context['proposed_json'])
        self.assertEqual(refused.context['mode'], 'review')
        self.assertEqual(stored_metadata(self.team), self.meta)
        self.apply_post(review.context['proposed_json'], confirm=True)
        self.assertEqual(stored_metadata(self.team)['name'], 'Renamed')

    def test_removing_all_members_stores_an_empty_list(self):
        blanks = {
            'members.0.email': '',
            'members.0.first_name': '',
            'members.0.last_name': '',
            'members.0.organization': '',
        }
        review = self.client.post(self.url, self.form_post(extra=blanks))
        self.assertEqual(review.context['mode'], 'review')
        self.apply_post(review.context['proposed_json'])
        self.assertEqual(stored_metadata(self.team)['members'], [])

    def test_invalid_member_email_shows_an_error_and_writes_nothing(self):
        response = self.review_response(extra={'members.0.email': 'not-an-email'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(response.context['errors'])
        self.assertEqual(stored_metadata(self.team), self.meta)

    def test_stale_fingerprint_is_refused_on_review_and_apply(self):
        data = self.form_post(description='Edited')
        review = self.review_response(description='Edited')
        changed = dict(self.meta, description='Changed elsewhere')
        EntityVersion.objects.filter(entity=self.team).update(metadata=changed)
        for payload in (
            data,
            {
                'action': 'apply',
                'fingerprint': data['fingerprint'],
                'proposed_json': review.context['proposed_json'],
            },
        ):
            response = self.client.post(self.url, payload)
            self.assertRedirects(response, self.url, fetch_redirect_response=False)
            self.assertIn(STALE_MESSAGE, message_texts(response))
            self.assertEqual(stored_metadata(self.team), changed)

    def test_gsc_breadcrumbs_use_the_plural_team_label(self):
        project = make_entity(family='gsc', meta=valid_project_meta(name='IP'))
        bind(self.editor, project, 'Editor', 3)
        team = make_team(project, valid_team_meta(name='IT'), family='gsc')
        response = self.client.get(reverse('project_team_update', args=[project.pk, team.pk]))
        self.assertEqual(response.status_code, 200)
        crumbs = response.context['breadcrumbs']
        self.assertEqual(crumbs[-3], ('Teams', reverse('project_team_list', args=[project.pk])))
        self.assertEqual(crumbs[-1], ('Update', None))

    def test_gsc_team_renders_and_validates(self):
        meta = valid_team_meta(name='IT')
        team = make_team(self.project, meta, family='gsc')
        url = reverse('project_team_update', args=[self.project.pk, team.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.post(url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(meta),
            'proposed_json': json.dumps({'name': ''}),
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(response.context['errors'])
        self.assertEqual(stored_metadata(team), meta)


class ProjectTeamUpdateEmbedTest(TeamUpdateTestBase):
    def test_embed_get_renders_without_chrome_and_is_same_origin_framable(self):
        response = self.client.get(self.url + '?embed=1')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['X-Frame-Options'], 'SAMEORIGIN')
        self.assertTrue(response.context['embed'])
        self.assertNotIn('breadcrumb', response.content.decode())

    def test_embed_apply_returns_the_done_page(self):
        data = self.form_post(description='Embedded', extra={'embed': '1'})
        review = self.client.post(self.url, data)
        self.assertEqual(review.context['mode'], 'review')
        response = self.client.post(self.url, {
            'action': 'apply',
            'embed': '1',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': review.context['proposed_json'],
        })
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'entity-update-done.html')
        self.assertEqual(response['X-Frame-Options'], 'SAMEORIGIN')
        self.assertEqual(stored_metadata(self.team)['description'], 'Embedded')

    def test_plain_page_is_not_framable_from_other_origins(self):
        response = self.client.get(self.url)
        self.assertNotEqual(response.get('X-Frame-Options'), 'SAMEORIGIN')
