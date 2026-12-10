import json
import re

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from pipes.domain.helpers.entity_form import build_entity_form_fields
from pipes.domain.helpers.entity_update import metadata_fingerprint, plan_hash, plan_update
from pipes.domain.models import EntityRelationship, EntityVersion
from pipes.domain.tests.form_helpers import post_from_fields
from pipes.family.contrib.default.schemas.model import ModelSchema
from pipes.project.tests.test_project_update_view import (
    bind,
    make_entity,
    message_texts,
    stored_metadata,
    valid_project_meta,
)

User = get_user_model()

STALE_MESSAGE = 'This model changed since you opened it. Reload and try again.'


def valid_model_meta(**over):
    meta = {
        'name': 'Reeds',
        'display_name': 'ReEDS',
        'type': 'Capacity Expansion',
        'description': 'A capacity model',
        'modeling_team': 'Alpha',
        'assumptions': ['a1', 'a2'],
        'requirements': {'load_growth': 0.02, 'years': [2025, 2030]},
        'scheduled_start': '2026-03-01',
        'scheduled_end': '2026-10-01',
        'expected_scenarios': ['base', 'high'],
        'scenario_mappings': [
            {
                'model_scenario': 'base',
                'project_scenarios': ['ref', 'ref2'],
                'description': 'maps base',
                'other': {'weight': 1},
            },
        ],
        'other': {'owner_note': 'keep'},
    }
    meta.update(over)
    return meta


def make_run(project, meta=None):
    run = make_entity(kind='project_run', meta=meta or {
        'name': 'Run One',
        'description': 'A run',
        'scheduled_start': '2026-02-01',
        'scheduled_end': '2026-12-01',
    })
    EntityRelationship.objects.create(source=project, target=run, label='runs')
    return run


def make_model(run, meta=None, family='default'):
    model = make_entity(family=family, kind='model', meta=valid_model_meta() if meta is None else meta)
    EntityRelationship.objects.create(source=run, target=model, label='requires')
    return model


class ModelUpdateTestBase(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.project = make_entity(meta=valid_project_meta())
        self.run = make_run(self.project)
        self.meta = valid_model_meta()
        self.model = make_model(self.run, self.meta)
        # Collaborators are bound to the PROJECT; the model has no bindings of its own.
        self.editor = User.objects.create_user(username='ed', password='pass', email='ed@x.com')
        bind(self.editor, self.project, 'Editor', 3)
        self.url = reverse('project_model_update', args=[self.project.pk, self.model.pk])
        self.client.force_login(self.editor)

    def form_post(self, meta=None, extra=None, **overrides):
        meta = self.meta if meta is None else meta
        data = post_from_fields(build_entity_form_fields(meta, ModelSchema))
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
            data['plan_hash'] = plan_hash(plan_update(self.model, json.loads(proposed_json)))
        return self.client.post(self.url, data)


class ProjectModelUpdateAccessTest(ModelUpdateTestBase):
    def test_route(self):
        self.assertEqual(self.url, f'/project/{self.project.pk}/models/{self.model.pk}/update/')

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

    def test_model_of_another_project_is_404(self):
        other = make_entity(meta=valid_project_meta(name='Other'))
        bind(self.editor, other, 'Editor', 3)
        url = reverse('project_model_update', args=[other.pk, self.model.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {}).status_code, 404)

    def test_404_comes_before_the_permission_check(self):
        other = make_entity(meta=valid_project_meta(name='Other'))
        stranger = User.objects.create_user(username='nobody', password='pass')
        self.client.force_login(stranger)
        url = reverse('project_model_update', args=[other.pk, self.model.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_non_model_entity_is_404(self):
        url = reverse('project_model_update', args=[self.project.pk, self.run.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_non_project_in_project_slot_is_404(self):
        url = reverse('project_model_update', args=[self.run.pk, self.model.pk])
        self.assertEqual(self.client.get(url).status_code, 404)


class ProjectModelUpdateGetTest(ModelUpdateTestBase):
    def test_get_renders_every_model_schema_field(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertEqual(len(response.context['fields']), len(ModelSchema.model_fields))
        body = response.content.decode()
        for name in (
            'name', 'display_name', 'type', 'description', 'modeling_team', 'assumptions',
            'requirements', 'scheduled_start', 'scheduled_end', 'expected_scenarios',
            'other', 'scenario_mappings.0.model_scenario',
            'scenario_mappings.0.project_scenarios', 'scenario_mappings.0.description',
            'scenario_mappings.0.other', 'scenario_mappings.__INDEX__.model_scenario',
            'scenario_mappings.__INDEX__.project_scenarios',
        ):
            self.assertIn(f'name="{name}"', body, name)

    def test_get_prefills_nested_values(self):
        body = self.client.get(self.url).content.decode()
        self.assertIn('ref2', body)
        self.assertIn('load_growth', body)
        self.assertIn('owner_note', body)
        self.assertIn('maps base', body)
        self.assertIn('value="2026-03-01"', body)

    def test_cancel_goes_to_the_model_detail(self):
        response = self.client.get(self.url)
        self.assertEqual(
            response.context['cancel_url'],
            reverse('project_model_detail', args=[self.project.pk, self.model.pk]),
        )

    def test_breadcrumbs(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['breadcrumbs'], [
            ('Project Space', reverse('project_space')),
            ('Projects', reverse('project_list')),
            (f'Project [{self.project.name}]', reverse('project_overview', args=[self.project.pk])),
            ('Models', reverse('project_model_list', args=[self.project.pk])),
            (
                f'Model [{self.model.name}]',
                reverse('project_model_detail', args=[self.project.pk, self.model.pk]),
            ),
            ('Update', None),
        ])

    def test_sidebar_uses_the_project_and_highlights_models(self):
        response = self.client.get(self.url)
        body = response.content.decode()
        self.assertEqual(response.context['sidebar_entity'], self.project)
        self.assertNotIn(f'/project/{self.model.pk}/', body)
        models_link = re.search(
            rf'<a href="/project/{self.project.pk}/models/" class="nav-link ([^"]*)"', body
        )
        self.assertIsNotNone(models_link)
        self.assertIn('active', models_link.group(1))
        overview_link = re.search(
            rf'<a href="/project/{self.project.pk}/overview/" class="nav-link ([^"]*)"', body
        )
        self.assertNotIn('active', overview_link.group(1))


class ProjectModelUpdateReviewTest(ModelUpdateTestBase):
    def test_untouched_review_changes_nothing(self):
        response = self.review_response()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertIn('No changes to apply.', message_texts(response))
        self.assertEqual(stored_metadata(self.model), self.meta)

    def test_edit_apply_redirects_to_the_detail_and_records_the_editor(self):
        extra = {
            'scenario_mappings.1.model_scenario': 'high',
            'scenario_mappings.1.project_scenarios': 'ref3',
            'scenario_mappings.1.description': 'maps high',
            'scenario_mappings.1.other': '',
        }
        review = self.client.post(self.url, self.form_post(
            description='Second description',
            assumptions='a1\na2\na3',
            extra=extra,
        ))
        self.assertEqual(review.status_code, 200)
        self.assertEqual(review.context['mode'], 'review')
        fields = {row['field'] for row in review.context['plan']['change_summary']}
        self.assertTrue({'description', 'assumptions', 'scenario_mappings'} <= fields, fields)
        self.assertEqual(stored_metadata(self.model), self.meta)

        proposed_json = review.context['proposed_json']
        proposed = json.loads(proposed_json)
        self.assertEqual(proposed['description'], 'Second description')
        self.assertEqual(proposed['assumptions'], ['a1', 'a2', 'a3'])
        self.assertEqual(len(proposed['scenario_mappings']), 2)
        self.assertEqual(proposed['scenario_mappings'][0]['project_scenarios'], ['ref', 'ref2'])
        self.assertEqual(proposed['scenario_mappings'][0]['other'], {'weight': 1})
        self.assertEqual(proposed['scenario_mappings'][1]['project_scenarios'], ['ref3'])
        self.assertEqual(proposed['requirements'], self.meta['requirements'])
        self.assertEqual(proposed['other'], {'owner_note': 'keep'})

        response = self.apply_post(proposed_json)
        self.assertRedirects(
            response,
            reverse('project_model_detail', args=[self.project.pk, self.model.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(stored_metadata(self.model), proposed)
        version = EntityVersion.objects.get(entity=self.model, is_current=True)
        self.assertEqual(version.updated_by, self.editor)
        self.assertIn('Model "Reeds" updated.', message_texts(response))

    def test_rename_syncs_the_entity_name(self):
        review = self.review_response(name='Renamed')
        self.apply_post(review.context['proposed_json'])
        self.model.refresh_from_db()
        self.assertEqual(self.model.name, 'Renamed')

    def test_invalid_input_rerenders_with_errors_and_writes_nothing(self):
        cases = {
            'end before start': {'scheduled_end': '2026-01-01'},
            'blank name': {'name': ''},
            'requirements not json': {'requirements': 'not json'},
            'bad date': {'scheduled_start': 'not a date'},
        }
        for label, overrides in cases.items():
            response = self.review_response(**overrides)
            self.assertEqual(response.status_code, 200, label)
            self.assertEqual(response.context['mode'], 'edit', label)
            self.assertTrue(response.context['errors'], label)
            self.assertEqual(stored_metadata(self.model), self.meta, label)

    def test_invalid_apply_writes_nothing(self):
        response = self.apply_post(json.dumps(valid_model_meta(scheduled_end='2026-01-01')))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(response.context['errors'])
        self.assertEqual(stored_metadata(self.model), self.meta)

    def test_date_change_warns_about_the_parent_run_window_and_still_applies(self):
        # Date rules fire only while the model is In Progress (it has a model run).
        model_run = make_entity(kind='model_run', meta={'name': 'MR'})
        EntityRelationship.objects.create(source=self.model, target=model_run, label='performs')
        review = self.review_response(scheduled_end='2027-06-01')
        self.assertEqual(review.context['mode'], 'review')
        impacts = review.context['plan']['impacts']
        self.assertTrue(impacts)
        self.assertTrue(all(i['impact'] == 'warning' for i in impacts))
        self.assertIn(self.model.pk, [i['entity_id'] for i in impacts])
        self.assertIn('scheduled_end', [i['field'] for i in impacts])
        self.assertTrue(review.context['can_apply'])
        self.assertTrue(review.context['needs_confirm'])
        self.assertContains(review, 'falls after parent')
        self.assertContains(review, 'name="confirm_warnings"')
        # The warnings must be confirmed: an unconfirmed apply writes nothing.
        refused = self.apply_post(review.context['proposed_json'])
        self.assertEqual(refused.context['mode'], 'review')
        self.assertEqual(stored_metadata(self.model), self.meta)
        self.apply_post(review.context['proposed_json'], confirm=True)
        self.assertEqual(stored_metadata(self.model)['scheduled_end'], '2027-06-01')

    def test_date_change_warns_about_a_started_task_outside_the_window(self):
        model_run = make_entity(kind='model_run', meta={'name': 'MR'})
        dataset = make_entity(kind='dataset', meta={'name': 'DS'})
        task = make_entity(kind='task', meta={
            'name': 'T', 'status': 'RUNNING',
            'scheduled_start': '2026-04-01', 'scheduled_end': '2026-09-01',
        })
        EntityRelationship.objects.create(source=self.model, target=model_run, label='performs')
        EntityRelationship.objects.create(source=model_run, target=dataset, label='produced')
        EntityRelationship.objects.create(source=dataset, target=task, label='used')
        review = self.review_response(scheduled_end='2026-08-01')
        impacts = review.context['plan']['impacts']
        child = [i for i in impacts if i['entity_id'] == task.pk]
        self.assertEqual(len(child), 1)
        self.assertEqual(child[0]['impact'], 'warning')
        self.assertEqual(child[0]['direction'], 'downstream')
        self.assertTrue(review.context['can_apply'])

    def test_stale_fingerprint_is_refused_on_review_and_apply(self):
        data = self.form_post(description='Edited')
        review = self.review_response(description='Edited')
        changed = dict(self.meta, description='Changed elsewhere')
        EntityVersion.objects.filter(entity=self.model).update(metadata=changed)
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
            self.assertEqual(stored_metadata(self.model), changed)


class ProjectModelUpdateTeamLinkTest(ModelUpdateTestBase):
    def test_apply_relinks_the_affiliated_team(self):
        for name in ('Alpha', 'Beta'):
            team = make_entity(kind='team', meta={'name': name, 'description': 'd', 'members': []})
            EntityRelationship.objects.create(source=self.project, target=team, label='_contains')
            if name == 'Alpha':
                EntityRelationship.objects.create(
                    source=team, target=self.model, label='affiliated'
                )
        review = self.review_response(modeling_team='Beta')
        self.assertEqual(review.context['mode'], 'review')
        self.apply_post(review.context['proposed_json'])
        edge = EntityRelationship.objects.get(target=self.model, label='affiliated')
        self.assertEqual(edge.source.name, 'Beta')
        self.assertEqual(edge.created_by, self.editor)


class ProjectModelUpdateGscTest(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.project = make_entity(family='gsc', meta=valid_project_meta(name='IP'))
        self.run = make_entity(family='gsc', kind='project_run', meta={
            'name': 'IR', 'scheduled_start': '2026-02-01', 'scheduled_end': '2026-12-01',
        })
        EntityRelationship.objects.create(source=self.project, target=self.run, label='runs')
        self.meta = valid_model_meta(name='IM')
        self.model = make_model(self.run, self.meta, family='gsc')
        self.editor = User.objects.create_user(username='ed', password='pass')
        bind(self.editor, self.project, 'Editor', 3)
        self.client.force_login(self.editor)
        self.url = reverse('project_model_update', args=[self.project.pk, self.model.pk])

    def test_gsc_model_renders_with_the_tool_label(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        crumbs = response.context['breadcrumbs']
        self.assertEqual(crumbs[-3], ('Tools', reverse('project_model_list', args=[self.project.pk])))
        self.assertEqual(crumbs[-2][0], f'Tool [{self.model.name}]')
        self.assertEqual(crumbs[-1], ('Update', None))
        self.assertEqual(response.context['label'], 'Tool')

    def test_gsc_model_validates_and_applies(self):
        bad = self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': json.dumps({'name': ''}),
        })
        self.assertEqual(bad.context['mode'], 'edit')
        self.assertTrue(bad.context['errors'])
        self.assertEqual(stored_metadata(self.model), self.meta)

        proposed = valid_model_meta(name='IM', description='Edited')
        response = self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': json.dumps(proposed),
        })
        self.assertRedirects(
            response,
            reverse('project_model_detail', args=[self.project.pk, self.model.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(stored_metadata(self.model)['description'], 'Edited')
        self.assertIn('Tool "IM" updated.', message_texts(response))


class ProjectModelUpdateEmbedTest(ModelUpdateTestBase):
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
        self.assertEqual(stored_metadata(self.model)['description'], 'Embedded')

    def test_plain_page_is_not_framable_from_other_origins(self):
        response = self.client.get(self.url)
        self.assertNotEqual(response.get('X-Frame-Options'), 'SAMEORIGIN')
