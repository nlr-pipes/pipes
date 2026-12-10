import json
import re

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from pipes.domain.helpers.entity_form import build_entity_form_fields
from pipes.domain.helpers.entity_update import metadata_fingerprint
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.domain.tests.form_helpers import post_from_fields
from pipes.family.contrib.default.schemas.project_run import ProjectRunSchema
from pipes.project.tests.test_project_update_view import (
    bind,
    ensure_family,
    make_entity,
    message_texts,
    stored_metadata,
    valid_project_meta,
)

User = get_user_model()

STALE_MESSAGE = 'This project run changed since you opened it. Reload and try again.'


def valid_run_meta(**over):
    meta = {
        'name': 'Run One',
        'description': 'First run',
        'assumptions': ['a1', 'a2'],
        'requirements': {'load_growth': 0.02, 'years': [2025, 2030]},
        'scenarios': ['base', 'high'],
        'scheduled_start': '2026-02-01',
        'scheduled_end': '2026-12-01',
        'topology': [
            {
                'from_model': 'reeds',
                'to_model': 'plexos',
                'handoffs': [
                    {
                        'description': 'capacity',
                        'scheduled_start': '2026-03-01',
                        'scheduled_end': '2026-04-01',
                        'notes': 'first note',
                    },
                ],
            },
        ],
        'legacy_flag': {'keep': True},
    }
    meta.update(over)
    return meta


class RunUpdateTestBase(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.project = make_entity(meta=valid_project_meta())
        self.meta = valid_run_meta()
        self.run = make_entity(kind='project_run', meta=self.meta)
        EntityRelationship.objects.create(source=self.project, target=self.run, label='runs')
        # Collaborators are bound to the PROJECT; the run has no bindings of its own.
        self.editor = User.objects.create_user(username='ed', password='pass', email='ed@x.com')
        bind(self.editor, self.project, 'Editor', 3)
        self.url = reverse('project_run_update', args=[self.project.pk, self.run.pk])
        self.client.force_login(self.editor)

    def form_post(self, meta=None, extra=None, **overrides):
        meta = self.meta if meta is None else meta
        data = post_from_fields(build_entity_form_fields(meta, ProjectRunSchema))
        data['fingerprint'] = metadata_fingerprint(meta)
        data['action'] = 'review'
        data.update(overrides)
        data.update(extra or {})
        return data

    def review_response(self, **overrides):
        return self.client.post(self.url, self.form_post(**overrides))

    def apply_post(self, proposed_json, meta=None):
        meta = self.meta if meta is None else meta
        return self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(meta),
            'proposed_json': proposed_json,
        })


class ProjectRunUpdateAccessTest(RunUpdateTestBase):
    def test_route(self):
        self.assertEqual(self.url, f'/project/{self.project.pk}/runs/{self.run.pk}/update/')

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

    def test_run_of_another_project_is_404(self):
        other = make_entity(meta=valid_project_meta(name='Other'))
        bind(self.editor, other, 'Editor', 3)
        url = reverse('project_run_update', args=[other.pk, self.run.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {}).status_code, 404)

    def test_non_run_entity_is_404(self):
        url = reverse('project_run_update', args=[self.project.pk, self.project.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_non_project_in_project_slot_is_404(self):
        url = reverse('project_run_update', args=[self.run.pk, self.run.pk])
        self.assertEqual(self.client.get(url).status_code, 404)


class ProjectRunUpdateGetTest(RunUpdateTestBase):
    def test_get_renders_every_schema_field(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertEqual(len(response.context['fields']), len(ProjectRunSchema.model_fields))
        body = response.content.decode()
        for name in (
            'name', 'description', 'assumptions', 'requirements', 'scenarios',
            'scheduled_start', 'scheduled_end',
            'topology.0.from_model', 'topology.0.to_model',
            'topology.0.handoffs.0.description', 'topology.0.handoffs.0.notes',
            'topology.__INDEX__.from_model',
            'topology.__INDEX__.handoffs.__INDEX__.description',
        ):
            self.assertIn(f'name="{name}"', body, name)
        self.assertRegex(body, r'<textarea[^>]*name="assumptions"[^>]*>\s*a1\s*a2\s*</textarea>')
        self.assertRegex(body, r'<textarea[^>]*name="requirements"')
        self.assertIn('load_growth', body)

    def test_get_shows_the_run_name_and_cancel_goes_to_the_run(self):
        response = self.client.get(self.url)
        body = response.content.decode()
        self.assertIn('Update', body)
        self.assertIn('Run One', body)
        self.assertEqual(
            response.context['cancel_url'],
            reverse('project_run_detail', args=[self.project.pk, self.run.pk]),
        )
        self.assertIn(
            f'href="/project/{self.project.pk}/runs/{self.run.pk}/" class="btn btn-outline-secondary',
            body,
        )

    def test_breadcrumbs(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['breadcrumbs'], [
            ('Project Space', reverse('project_space')),
            ('Projects', reverse('project_list')),
            (f'Project [{self.project.name}]', reverse('project_overview', args=[self.project.pk])),
            ('Runs', reverse('project_run_list', args=[self.project.pk])),
            (
                f'Project Run [{self.run.name}]',
                reverse('project_run_detail', args=[self.project.pk, self.run.pk]),
            ),
            ('Update', None),
        ])

    def test_sidebar_uses_the_project_and_highlights_runs(self):
        response = self.client.get(self.url)
        body = response.content.decode()
        self.assertEqual(response.context['sidebar_entity'], self.project)
        self.assertIn(f'href="/project/{self.project.pk}/overview/"', body)
        self.assertIn(f'href="/project/{self.project.pk}/runs/"', body)
        self.assertNotIn(f'/project/{self.run.pk}/', body)
        runs_link = re.search(
            rf'<a href="/project/{self.project.pk}/runs/" class="nav-link ([^"]*)"', body
        )
        self.assertIsNotNone(runs_link)
        self.assertIn('active', runs_link.group(1))
        overview_link = re.search(
            rf'<a href="/project/{self.project.pk}/overview/" class="nav-link ([^"]*)"', body
        )
        self.assertNotIn('active', overview_link.group(1))

    def test_project_update_sidebar_is_unchanged(self):
        response = self.client.get(reverse('project_update', args=[self.project.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['sidebar_entity'], self.project)
        self.assertIn(f'href="/project/{self.project.pk}/overview/"', response.content.decode())


class ProjectRunUpdateReviewTest(RunUpdateTestBase):
    def test_untouched_review_changes_nothing(self):
        response = self.review_response()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertIn('No changes to apply.', message_texts(response))
        self.assertEqual(stored_metadata(self.run), self.meta)

    def test_edit_assumptions_requirements_and_handoff_note(self):
        extra = {
            'assumptions': 'a1\na2\na3',
            'requirements': json.dumps({'load_growth': 0.03, 'years': [2025, 2030]}),
            'topology.0.handoffs.0.notes': 'second note',
        }
        review = self.client.post(self.url, self.form_post(extra=extra))
        self.assertEqual(review.status_code, 200)
        self.assertEqual(review.context['mode'], 'review')
        summary = review.context['plan']['change_summary']
        fields = {row['field'] for row in summary}
        self.assertTrue(
            {'assumptions', 'requirements', 'topology'} <= fields, summary
        )
        self.assertEqual(stored_metadata(self.run), self.meta)

        proposed_json = review.context['proposed_json']
        proposed = json.loads(proposed_json)
        self.assertEqual(proposed['assumptions'], ['a1', 'a2', 'a3'])
        self.assertEqual(proposed['requirements'], {'load_growth': 0.03, 'years': [2025, 2030]})
        self.assertEqual(proposed['topology'][0]['handoffs'][0]['notes'], 'second note')
        self.assertEqual(proposed['legacy_flag'], {'keep': True})

        response = self.apply_post(proposed_json)
        self.assertRedirects(
            response,
            reverse('project_run_detail', args=[self.project.pk, self.run.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(stored_metadata(self.run), proposed)
        version = EntityVersion.objects.get(entity=self.run, is_current=True)
        self.assertEqual(version.updated_by, self.editor)
        self.assertIn('Project Run "Run One" updated.', message_texts(response))

    def test_rename_syncs_the_entity_name(self):
        review = self.review_response(name='Renamed Run')
        self.apply_post(review.context['proposed_json'])
        self.run.refresh_from_db()
        self.assertEqual(self.run.name, 'Renamed Run')

    def test_shrinking_end_flags_a_downstream_model(self):
        model = make_entity(
            kind='model',
            meta={'name': 'M', 'scheduled_start': '2026-03-01', 'scheduled_end': '2026-11-01'},
        )
        EntityRelationship.objects.create(source=self.run, target=model, label='requires')
        # The run is In Progress once a model has a model run; date rules fire only then.
        model_run = make_entity(kind='model_run', meta={'name': 'MR'})
        EntityRelationship.objects.create(source=model, target=model_run, label='performs')
        response = self.review_response(scheduled_end='2026-06-01')
        self.assertEqual(response.context['mode'], 'review')
        impacts = response.context['plan']['impacts']
        # The date rule lists the In Progress model as a warning; the run gets no row of its own.
        self.assertEqual([i['entity_id'] for i in impacts], [model.pk])
        self.assertEqual({i['impact'] for i in impacts}, {'warning'})
        self.assertTrue(response.context['can_apply'])

    def test_invalid_input_rerenders_with_errors_and_writes_nothing(self):
        cases = {
            'end before start': {'scheduled_end': '2026-01-01'},
            'requirements not json': {'requirements': 'not json'},
            'blank name': {'name': ''},
        }
        for label, overrides in cases.items():
            response = self.review_response(**overrides)
            self.assertEqual(response.status_code, 200, label)
            self.assertEqual(response.context['mode'], 'edit', label)
            self.assertTrue(response.context['errors'], label)
            self.assertEqual(stored_metadata(self.run), self.meta, label)

    def test_stale_fingerprint_is_refused_on_review_and_apply(self):
        data = self.form_post(description='Edited')
        review = self.review_response(description='Edited')
        changed = dict(self.meta, description='Changed elsewhere')
        EntityVersion.objects.filter(entity=self.run).update(metadata=changed)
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
            self.assertEqual(stored_metadata(self.run), changed)

    def test_gsc_run_renders_and_validates(self):
        meta = valid_run_meta(name='IR')
        run = make_entity(family='gsc', kind='project_run', meta=meta)
        EntityRelationship.objects.create(source=self.project, target=run, label='runs')
        url = reverse('project_run_update', args=[self.project.pk, run.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.post(url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(meta),
            'proposed_json': json.dumps({'name': ''}),
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(response.context['errors'])
        self.assertEqual(stored_metadata(run), meta)

    def test_editor_on_another_owning_project_can_update(self):
        second = make_entity(meta=valid_project_meta(name='Second'))
        EntityRelationship.objects.create(source=second, target=self.run, label='runs')
        other_editor = User.objects.create_user(username='ed2', password='pass')
        bind(other_editor, second, 'Editor', 3)
        self.client.force_login(other_editor)
        url = reverse('project_run_update', args=[second.pk, self.run.pk])
        self.assertEqual(self.client.get(url).status_code, 200)


class ProjectRunDetailUpdateEntryPointTest(RunUpdateTestBase):
    """The Actions menu offers Update to Editors; Delete stays Admin-only."""

    def setUp(self):
        super().setUp()
        self.detail_url = reverse('project_run_detail', args=[self.project.pk, self.run.pk])
        self.update_href = f'href="{self.url}"'

    def get_as(self, role_name, level):
        user = User.objects.create_user(username=f'u_{role_name.lower()}', password='pass')
        bind(user, self.project, role_name, level)
        self.client.force_login(user)
        return self.client.get(self.detail_url)

    def test_editor_sees_update_but_not_delete(self):
        response = self.get_as('Editor', 3)
        self.assertTrue(response.context['is_editor'])
        self.assertContains(response, self.update_href)
        self.assertContains(response, 'Update Project Run')
        self.assertNotContains(response, 'deleteRunModal')
        self.assertNotContains(response, 'Danger Zone')

    def test_admin_sees_update_and_delete(self):
        response = self.get_as('Admin', 5)
        self.assertContains(response, self.update_href)
        self.assertContains(response, 'Danger Zone')
        self.assertContains(response, 'deleteRunModal')

    def test_viewer_and_contributor_see_no_update(self):
        for name, level in (('Viewer', 1), ('Contributor', 2)):
            response = self.get_as(name, level)
            self.assertFalse(response.context['is_editor'], name)
            self.assertNotContains(response, self.update_href)
            self.assertNotContains(response, 'deleteRunModal')
            self.assertNotContains(response, 'Danger Zone')

    def test_superuser_sees_update(self):
        admin = User.objects.create_superuser(username='root', password='pass', email='r@x.com')
        self.client.force_login(admin)
        self.assertContains(self.client.get(self.detail_url), self.update_href)

    def test_run_root_node_carries_its_entity_pk_for_the_pipeline_panel(self):
        response = self.get_as('Editor', 3)
        self.assertContains(response, f'runMeta._entity_pk = {self.run.pk};')

