import json
import re

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from pipes.domain.helpers.entity_form import build_entity_form_fields
from pipes.domain.helpers.entity_update import apply_update, metadata_fingerprint, plan_hash, plan_update
from pipes.domain.models import EntityRelationship, EntityVersion
from pipes.domain.tests.form_helpers import post_from_fields
from pipes.family.contrib.default.schemas.model_run import ModelRunSchema
from pipes.project.tests.test_project_model_update_view import make_model, make_run
from pipes.project.tests.test_project_update_view import (
    bind,
    make_entity,
    message_texts,
    stored_metadata,
    valid_project_meta,
)

User = get_user_model()

STALE_MESSAGE = 'This model run changed since you opened it. Reload and try again.'


def valid_model_run_meta(**over):
    meta = {
        'name': 'Run 2026-Q1',
        'description': 'A model run',
        'version': 'v1.2',
        'assumptions': ['a1', 'a2'],
        'notes': 'Some notes',
        'source_code': {
            'location': 'https://example.org/repo.git',
            'branch': 'main',
            'tag': 'v1',
            'image': 'repo:1',
        },
        'config': {'threads': 4, 'flags': ['x', 'y']},
        'env_deps': {'python': '3.12'},
    }
    meta.update(over)
    return meta


def make_model_run(model, meta=None, family='default'):
    model_run = make_entity(
        family=family, kind='model_run',
        meta=valid_model_run_meta() if meta is None else meta,
    )
    EntityRelationship.objects.create(source=model, target=model_run, label='performs')
    return model_run


class ModelRunUpdateTestBase(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.project = make_entity(meta=valid_project_meta())
        self.run = make_run(self.project)
        self.model = make_model(self.run)
        self.meta = valid_model_run_meta()
        self.model_run = make_model_run(self.model, self.meta)
        # Collaborators are bound to the PROJECT; the model run has no bindings of its own.
        self.editor = User.objects.create_user(username='ed', password='pass', email='ed@x.com')
        bind(self.editor, self.project, 'Editor', 3)
        self.url = reverse('project_model_run_update', args=[self.project.pk, self.model_run.pk])
        self.detail_url = reverse(
            'project_model_run_detail', args=[self.project.pk, self.model.pk, self.model_run.pk]
        )
        self.client.force_login(self.editor)

    def form_post(self, meta=None, extra=None, **overrides):
        meta = self.meta if meta is None else meta
        data = post_from_fields(build_entity_form_fields(meta, ModelRunSchema, kind='model_run'))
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
            data['plan_hash'] = plan_hash(plan_update(self.model_run, json.loads(proposed_json)))
        return self.client.post(self.url, data)


class ProjectModelRunUpdateAccessTest(ModelRunUpdateTestBase):
    def test_route(self):
        self.assertEqual(
            self.url, f'/project/{self.project.pk}/model-runs/{self.model_run.pk}/update/'
        )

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

    def test_model_run_of_another_project_is_404(self):
        other = make_entity(meta=valid_project_meta(name='Other'))
        bind(self.editor, other, 'Editor', 3)
        url = reverse('project_model_run_update', args=[other.pk, self.model_run.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {}).status_code, 404)

    def test_404_comes_before_the_permission_check(self):
        other = make_entity(meta=valid_project_meta(name='Other'))
        stranger = User.objects.create_user(username='nobody', password='pass')
        self.client.force_login(stranger)
        url = reverse('project_model_run_update', args=[other.pk, self.model_run.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_non_model_run_entity_is_404(self):
        for entity in (self.model, self.run):
            url = reverse('project_model_run_update', args=[self.project.pk, entity.pk])
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_non_project_in_project_slot_is_404(self):
        url = reverse('project_model_run_update', args=[self.run.pk, self.model_run.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_model_run_with_no_performs_edge_is_404(self):
        EntityRelationship.objects.filter(target=self.model_run, label='performs').delete()
        # Still reachable through some other edge, so it stays in downstream(project).
        EntityRelationship.objects.create(
            source=self.model, target=self.model_run, label='produced'
        )
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.post(self.url, {}).status_code, 404)

    def test_a_model_run_outside_the_project_tree_is_404(self):
        orphan = make_entity(kind='model_run', meta=valid_model_run_meta(name='Orphan'))
        url = reverse('project_model_run_update', args=[self.project.pk, orphan.pk])
        self.assertEqual(self.client.get(url).status_code, 404)


class ProjectModelRunUpdateGetTest(ModelRunUpdateTestBase):
    def test_get_renders_every_model_run_schema_field(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertEqual(len(response.context['fields']), len(ModelRunSchema.model_fields))
        by_name = {f.name: f for f in response.context['fields']}
        self.assertEqual(by_name['assumptions'].widget, 'list')
        self.assertEqual(by_name['source_code'].widget, 'group')
        self.assertEqual(by_name['config'].widget, 'readonly')
        self.assertEqual(by_name['env_deps'].widget, 'readonly')
        self.assertEqual(by_name['version'].widget, 'readonly')
        body = response.content.decode()
        for name in (
            'name', 'description', 'assumptions', 'notes',
            'source_code.location', 'source_code.branch', 'source_code.tag',
            'source_code.image',
        ):
            self.assertIn(f'name="{name}"', body, name)
        self.assertRegex(body, r'<textarea[^>]*name="assumptions"')
        # The fixed fields (ADR 0038 §4) have no input: they are shown, not edited.
        for name in ('version', 'config', 'env_deps'):
            self.assertNotIn(f'name="{name}"', body, name)
        self.assertEqual(body.count('Cannot be edited on a model run; create a new model run instead.'), 3)
        self.assertIn('&quot;threads&quot;: 4', body)
        self.assertIn('v1.2', body)

    def test_the_embedded_form_locks_the_same_fields(self):
        body = self.client.get(self.url + '?embed=1').content.decode()
        for name in ('version', 'config', 'env_deps'):
            self.assertNotIn(f'name="{name}"', body, name)
        self.assertEqual(body.count('Cannot be edited on a model run; create a new model run instead.'), 3)

    def test_an_untouched_submit_changes_nothing_and_raises_no_conflict(self):
        review = self.client.post(self.url, self.form_post())
        self.assertEqual(review.context['mode'], 'edit')  # no changes: back on the edit page
        self.assertEqual(stored_metadata(self.model_run), self.meta)
        review = self.review_response(description='Edited')
        self.assertTrue(review.context['can_apply'])
        self.assertEqual(json.loads(review.context['proposed_json'])['config'], self.meta['config'])

    def test_a_crafted_proposal_that_changes_a_fixed_field_conflicts_on_apply(self):
        proposed = dict(self.meta, config={'threads': 99})
        response = self.apply_post(json.dumps(proposed), confirm=True)
        self.assertEqual(response.context['mode'], 'review')
        self.assertFalse(response.context['can_apply'])
        self.assertEqual(stored_metadata(self.model_run), self.meta)

    def test_get_prefills_values(self):
        body = self.client.get(self.url).content.decode()
        self.assertIn('v1.2', body)
        self.assertIn('https://example.org/repo.git', body)
        self.assertIn('repo:1', body)
        self.assertIn('threads', body)
        self.assertIn('python', body)
        self.assertIn('a2', body)

    def test_cancel_goes_to_the_model_run_detail_through_the_owning_model(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['cancel_url'], self.detail_url)
        self.assertIn(f'/models/{self.model.pk}/runs/{self.model_run.pk}/', self.detail_url)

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
            (f'Model Run [{self.model_run.name}]', self.detail_url),
            ('Update', None),
        ])

    def test_sidebar_uses_the_project_and_highlights_models(self):
        response = self.client.get(self.url)
        body = response.content.decode()
        self.assertEqual(response.context['sidebar_entity'], self.project)
        self.assertNotIn(f'/project/{self.model_run.pk}/', body)
        models_link = re.search(
            rf'<a href="/project/{self.project.pk}/models/" class="nav-link ([^"]*)"', body
        )
        self.assertIsNotNone(models_link)
        self.assertIn('active', models_link.group(1))
        overview_link = re.search(
            rf'<a href="/project/{self.project.pk}/overview/" class="nav-link ([^"]*)"', body
        )
        self.assertNotIn('active', overview_link.group(1))

    def test_models_sidebar_item_is_active_on_the_model_run_detail_page(self):
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, 200)
        models_link = re.search(
            rf'<a href="/project/{self.project.pk}/models/" class="nav-link ([^"]*)"',
            response.content.decode(),
        )
        self.assertIsNotNone(models_link)
        self.assertIn('active', models_link.group(1))

    def test_model_run_without_source_code_renders_an_empty_group(self):
        meta = valid_model_run_meta()
        del meta['source_code']
        EntityVersion.objects.filter(entity=self.model_run).update(metadata=meta)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('name="source_code.branch"', response.content.decode())


class ProjectModelRunUpdateOwningModelTest(ModelRunUpdateTestBase):
    def test_lowest_pk_performing_model_in_the_project_is_used(self):
        second_model = make_model(self.run)
        EntityRelationship.objects.create(
            source=second_model, target=self.model_run, label='performs'
        )
        response = self.client.get(self.url)
        self.assertEqual(response.context['cancel_url'], self.detail_url)

    def test_each_model_run_redirects_to_its_own_model_within_one_project(self):
        second_run = make_run(self.project, meta={
            'name': 'Run Two', 'description': 'd',
            'scheduled_start': '2026-02-01', 'scheduled_end': '2026-12-01',
        })
        second_model = make_model(second_run)
        second_model_run = make_model_run(
            second_model, valid_model_run_meta(name='Second run')
        )
        cases = (
            (self.model_run, self.model, self.meta),
            (second_model_run, second_model, valid_model_run_meta(name='Second run')),
        )
        for model_run, model, meta in cases:
            url = reverse('project_model_run_update', args=[self.project.pk, model_run.pk])
            detail = reverse(
                'project_model_run_detail', args=[self.project.pk, model.pk, model_run.pk]
            )
            self.assertEqual(self.client.get(url).context['cancel_url'], detail)
            review = self.client.post(url, {
                **post_from_fields(build_entity_form_fields(meta, ModelRunSchema)),
                'fingerprint': metadata_fingerprint(meta),
                'action': 'review',
                'notes': f'Edited {model_run.pk}',
            })
            self.assertEqual(review.context['mode'], 'review')
            response = self.client.post(url, {
                'action': 'apply',
                'fingerprint': metadata_fingerprint(meta),
                'proposed_json': review.context['proposed_json'],
            })
            self.assertRedirects(response, detail, fetch_redirect_response=False)

    def test_a_performing_model_of_another_project_is_ignored(self):
        other_project = make_entity(meta=valid_project_meta(name='Other'))
        other_run = make_run(other_project)
        other_model = make_model(other_run)
        # Lower pk would not matter: it is simply not in downstream(project).
        EntityRelationship.objects.create(
            source=other_model, target=self.model_run, label='performs'
        )
        response = self.client.get(self.url)
        self.assertEqual(response.context['cancel_url'], self.detail_url)


class ProjectModelRunUpdateReviewTest(ModelRunUpdateTestBase):
    def test_untouched_review_changes_nothing(self):
        response = self.review_response()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertIn('No changes to apply.', message_texts(response))
        self.assertEqual(stored_metadata(self.model_run), self.meta)

    def test_edit_apply_redirects_to_the_detail_and_records_the_editor(self):
        review = self.client.post(self.url, self.form_post(
            assumptions='a1\na2\na3',
            notes='Edited notes',
            extra={'source_code.branch': 'release'},
        ))
        self.assertEqual(review.status_code, 200)
        self.assertEqual(review.context['mode'], 'review')
        fields = {row['field'] for row in review.context['plan']['change_summary']}
        self.assertTrue({'assumptions', 'notes', 'source_code'} <= fields, fields)
        self.assertEqual(stored_metadata(self.model_run), self.meta)

        proposed_json = review.context['proposed_json']
        proposed = json.loads(proposed_json)
        self.assertEqual(proposed['assumptions'], ['a1', 'a2', 'a3'])
        self.assertEqual(proposed['config'], {'threads': 4, 'flags': ['x', 'y']})
        self.assertEqual(proposed['source_code']['branch'], 'release')
        self.assertEqual(proposed['source_code']['location'], 'https://example.org/repo.git')
        self.assertEqual(proposed['env_deps'], {'python': '3.12'})
        self.assertEqual(proposed['version'], 'v1.2')

        response = self.apply_post(proposed_json, confirm=True)
        self.assertRedirects(response, self.detail_url, fetch_redirect_response=False)
        self.assertEqual(stored_metadata(self.model_run), proposed)
        version = EntityVersion.objects.get(entity=self.model_run, is_current=True)
        self.assertEqual(version.updated_by, self.editor)
        self.assertIn('Model Run "Run 2026-Q1" updated.', message_texts(response))

    def test_key_field_edit_needs_the_confirm_tick(self):
        # A model run is In Progress from creation, so a Key Non-structural edit is a warning.
        review = self.review_response(name='Renamed run')
        self.assertTrue(review.context['needs_confirm'])
        self.assertTrue(review.context['can_apply'])
        refused = self.apply_post(review.context['proposed_json'])
        self.assertEqual(refused.status_code, 200)
        self.assertEqual(stored_metadata(self.model_run), self.meta)
        accepted = self.apply_post(review.context['proposed_json'], confirm=True)
        self.assertEqual(accepted.status_code, 302)
        self.assertEqual(stored_metadata(self.model_run)['name'], 'Renamed run')

    def test_env_deps_edit_is_a_conflict_and_nothing_is_written(self):
        review = self.review_response(env_deps='{"python": "3.13", "numpy": "2.0"}')
        self.assertEqual(review.context['mode'], 'review')
        self.assertFalse(review.context['can_apply'])
        impacts = review.context['plan']['impacts']
        self.assertEqual([(r['field'], r['impact']) for r in impacts], [('env_deps', 'conflict')])
        self.assertIn('clone the model run', impacts[0]['message'])
        refused = self.apply_post(review.context['proposed_json'], confirm=True)
        self.assertEqual(refused.status_code, 200)
        self.assertEqual(stored_metadata(self.model_run), self.meta)

    def test_config_edit_is_a_conflict_and_nothing_is_written(self):
        review = self.review_response(config='{"threads": 8, "flags": ["x"]}')
        self.assertEqual(review.context['mode'], 'review')
        self.assertFalse(review.context['can_apply'])
        refused = self.apply_post(review.context['proposed_json'], confirm=True)
        self.assertEqual(refused.status_code, 200)
        self.assertEqual(stored_metadata(self.model_run), self.meta)

    def test_rename_syncs_the_entity_name_and_keeps_the_produced_datasets(self):
        dataset = make_entity(kind='dataset', meta={'name': 'D'})
        EntityRelationship.objects.create(
            source=self.model_run, target=dataset, label='produced'
        )
        review = self.review_response(name='Renamed')
        self.apply_post(review.context['proposed_json'], confirm=True)
        self.model_run.refresh_from_db()
        self.assertEqual(self.model_run.name, 'Renamed')
        self.assertTrue(
            EntityRelationship.objects.filter(
                source=self.model_run, target=dataset, label='produced'
            ).exists()
        )

    def test_no_impact_warnings_for_a_model_run(self):
        review = self.review_response(description='Edited')
        self.assertEqual(review.context['plan']['impacts'], [])
        self.assertTrue(review.context['can_apply'])

    def test_invalid_input_rerenders_with_errors_and_writes_nothing(self):
        cases = {
            'blank name': {'name': ''},
            'config not json': {'config': 'not json'},
            'env_deps not json': {'env_deps': 'not json'},
        }
        for label, overrides in cases.items():
            response = self.review_response(**overrides)
            self.assertEqual(response.status_code, 200, label)
            self.assertEqual(response.context['mode'], 'edit', label)
            self.assertTrue(response.context['errors'], label)
            self.assertEqual(stored_metadata(self.model_run), self.meta, label)

    def test_version_edit_is_a_conflict_and_nothing_is_written(self):
        # The schema accepts a blank version, so the review step is reached; the field rule refuses it.
        for value in ('', 'v9'):
            review = self.review_response(version=value)
            self.assertEqual(review.context['mode'], 'review', value)
            self.assertFalse(review.context['can_apply'], value)
            impacts = review.context['plan']['impacts']
            self.assertEqual([(r['field'], r['impact']) for r in impacts], [('version', 'conflict')])
            refused = self.apply_post(review.context['proposed_json'], confirm=True)
            self.assertEqual(refused.status_code, 200, value)
            self.assertEqual(stored_metadata(self.model_run)['version'], 'v1.2', value)

    def test_rerender_keeps_the_attempted_values(self):
        response = self.review_response(name='', config='not json')
        body = response.content.decode()
        self.assertIn('not json', body)
        self.assertEqual(response.context['mode'], 'edit')

    def test_invalid_apply_writes_nothing(self):
        blank_name = valid_model_run_meta(name='')
        response = self.apply_post(json.dumps(blank_name), confirm=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(response.context['errors'])
        self.assertEqual(stored_metadata(self.model_run), self.meta)

    def test_clearing_source_code_keeps_the_key_absent_when_it_was_absent(self):
        meta = valid_model_run_meta()
        del meta['source_code']
        EntityVersion.objects.filter(entity=self.model_run).update(metadata=meta)
        self.meta = meta
        review = self.review_response()
        self.assertIn('No changes to apply.', message_texts(review))
        self.assertEqual(stored_metadata(self.model_run), meta)

    def test_stale_fingerprint_is_refused_on_review_and_apply(self):
        data = self.form_post(description='Edited')
        review = self.review_response(description='Edited')
        changed = dict(self.meta, description='Changed elsewhere')
        EntityVersion.objects.filter(entity=self.model_run).update(metadata=changed)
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
            self.assertEqual(stored_metadata(self.model_run), changed)


class ProjectModelRunUpdateDeepAncestryTest(ModelRunUpdateTestBase):
    def test_redirect_carries_the_model_pk_for_a_model_required_by_two_runs(self):
        run_two = make_run(self.project, meta={
            'name': 'Run Two', 'description': 'd',
            'scheduled_start': '2026-02-01', 'scheduled_end': '2026-12-01',
        })
        EntityRelationship.objects.create(source=run_two, target=self.model, label='requires')
        review = self.review_response(description='Edited')
        response = self.apply_post(review.context['proposed_json'])
        self.assertRedirects(response, self.detail_url, fetch_redirect_response=False)
        self.assertIn(f'/models/{self.model.pk}/', response['Location'])


class ProjectModelRunUpdateGscTest(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.project = make_entity(family='gsc', meta=valid_project_meta(name='IP'))
        self.run = make_entity(family='gsc', kind='project_run', meta={
            'name': 'IR', 'scheduled_start': '2026-02-01', 'scheduled_end': '2026-12-01',
        })
        EntityRelationship.objects.create(source=self.project, target=self.run, label='runs')
        self.model = make_model(self.run, family='gsc')
        self.meta = valid_model_run_meta(name='IMR')
        self.model_run = make_model_run(self.model, self.meta, family='gsc')
        self.editor = User.objects.create_user(username='ed', password='pass')
        bind(self.editor, self.project, 'Editor', 3)
        self.client.force_login(self.editor)
        self.url = reverse('project_model_run_update', args=[self.project.pk, self.model_run.pk])

    def test_gsc_model_run_renders_with_the_tool_run_label(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        crumbs = response.context['breadcrumbs']
        self.assertEqual(crumbs[-4], ('Tools', reverse('project_model_list', args=[self.project.pk])))
        self.assertEqual(crumbs[-3][0], f'Tool [{self.model.name}]')
        self.assertEqual(crumbs[-2][0], f'Tool Run [{self.model_run.name}]')
        self.assertEqual(crumbs[-1], ('Update', None))
        self.assertEqual(response.context['label'], 'Tool Run')

    def test_gsc_model_run_validates_and_applies(self):
        bad = self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': json.dumps(valid_model_run_meta(name='')),
            'confirm_warnings': 'on',
        })
        self.assertEqual(bad.context['mode'], 'edit')
        self.assertTrue(bad.context['errors'])
        self.assertEqual(stored_metadata(self.model_run), self.meta)

        proposed = valid_model_run_meta(name='IMR', notes='Edited')
        response = self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': json.dumps(proposed),
        })
        self.assertRedirects(
            response,
            reverse(
                'project_model_run_detail',
                args=[self.project.pk, self.model.pk, self.model_run.pk],
            ),
            fetch_redirect_response=False,
        )
        self.assertEqual(stored_metadata(self.model_run)['notes'], 'Edited')
        self.assertIn('Tool Run "IMR" updated.', message_texts(response))


class ProjectModelRunUpdateEmbedTest(ModelRunUpdateTestBase):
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
        self.assertEqual(stored_metadata(self.model_run)['description'], 'Embedded')

    def test_plain_page_is_not_framable_from_other_origins(self):
        response = self.client.get(self.url)
        self.assertNotEqual(response.get('X-Frame-Options'), 'SAMEORIGIN')


class ModelRunApplyUpdateTest(ModelRunUpdateTestBase):
    """The update form and the pipeline drawer apply through `apply_update`, with the same validator."""

    def test_project_level_editor_applies_a_model_run_change(self):
        result = apply_update(self.model_run, valid_model_run_meta(notes='From the drawer'), self.editor)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(stored_metadata(self.model_run)['notes'], 'From the drawer')

    def test_invalid_metadata_is_refused_and_writes_nothing(self):
        invalid = valid_model_run_meta(name='')
        result = apply_update(self.model_run, invalid, self.editor)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, 'invalid')
        self.assertEqual(stored_metadata(self.model_run), self.meta)
