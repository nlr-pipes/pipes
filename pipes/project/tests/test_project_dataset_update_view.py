import json
import re

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from pipes.domain.helpers.entity_form import build_entity_form_fields, read_entity_form_submission
from pipes.domain.helpers.entity_update import apply_update, metadata_fingerprint, plan_hash, plan_update
from pipes.domain.models import EntityRelationship, EntityVersion
from pipes.domain.tests.form_helpers import post_from_fields
from pipes.family.contrib.default.schemas.dataset import DatasetSchema
from pipes.project.tests.test_project_model_run_update_view import (
    make_model_run,
    valid_model_run_meta,
)
from pipes.project.tests.test_project_model_update_view import (
    make_model,
    make_run,
    valid_model_meta,
)
from pipes.project.tests.test_project_update_view import (
    bind,
    make_entity,
    message_texts,
    stored_metadata,
    valid_project_meta,
)

User = get_user_model()

STALE_MESSAGE = 'This dataset changed since you opened it. Reload and try again.'

SECOND_RUN_META = {
    'name': 'Run Two', 'description': 'd',
    'scheduled_start': '2026-02-01', 'scheduled_end': '2026-12-01',
}


def valid_dataset_meta(**over):
    meta = {
        'name': 'Load Profile',
        'display_name': 'Load profile',
        'description': 'Hourly load',
        'version': 'v3',
        'hash_value': 'abc123',
        'previous_version': 'v2',
        'data_format': 'parquet',
        'schema_info': 'one row per hour',
        'location': {'bucket': 's3://data', 'path': {'dir': 'load', 'parts': [1, 2]}},
        'registration_author': {
            'email': 'ann@example.org', 'first_name': 'Ann',
            'last_name': 'Lee', 'organization': 'Org',
        },
        'weather_years': [2007, 2012],
        'model_years': [2030, 2040],
        'units': ['MW', 'MWh'],
        'temporal_info': {'extent': '2030', 'fidelity': 'hourly', 'other': {'tz': 'UTC'}},
        'spatial_info': {'extent': 'CONUS', 'fidelity': 'county', 'other': {'crs': 'EPSG:4326'}},
        'scenarios': ['base', 'high'],
        'sensitivities': ['s1'],
        'source_code': {
            'location': 'https://example.org/repo.git', 'branch': 'main',
            'tag': 'v1', 'image': 'repo:1',
        },
        'relevant_links': ['https://example.org/a', 'https://example.org/b'],
        'comments': 'registered',
        'resource_url': 'https://example.org/res',
        'other': {'note': 'keep'},
    }
    meta.update(over)
    return meta


def make_dataset(model_run, meta=None, family='default'):
    dataset = make_entity(
        family=family, kind='dataset',
        meta=valid_dataset_meta() if meta is None else meta,
    )
    EntityRelationship.objects.create(source=model_run, target=dataset, label='produced')
    return dataset


class DatasetUpdateTestBase(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.project = make_entity(meta=valid_project_meta())
        self.run = make_run(self.project)
        self.model = make_model(self.run)
        self.model_run = make_model_run(self.model)
        self.meta = valid_dataset_meta()
        self.dataset = make_dataset(self.model_run, self.meta)
        # Collaborators are bound to the PROJECT; the dataset has no bindings of its own.
        self.editor = User.objects.create_user(username='ed', password='pass', email='ed@x.com')
        bind(self.editor, self.project, 'Editor', 3)
        self.url = reverse('project_dataset_update', args=[self.project.pk, self.dataset.pk])
        self.detail_url = self.detail_for(self.run, self.model, self.model_run, self.dataset)
        self.client.force_login(self.editor)

    def detail_for(self, run, model, model_run, dataset):
        return reverse(
            'project_dataset_detail',
            args=[self.project.pk, run.pk, model.pk, model_run.pk, dataset.pk],
        )

    def form_post(self, meta=None, extra=None, **overrides):
        meta = self.meta if meta is None else meta
        data = post_from_fields(build_entity_form_fields(meta, DatasetSchema))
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
            data['plan_hash'] = plan_hash(plan_update(self.dataset, json.loads(proposed_json)))
        return self.client.post(self.url, data)


class ProjectDatasetUpdateAccessTest(DatasetUpdateTestBase):
    def test_route_does_not_clash_with_the_list_route(self):
        self.assertEqual(
            self.url, f'/project/{self.project.pk}/datasets/{self.dataset.pk}/update/'
        )
        self.assertEqual(
            reverse('project_dataset_list', args=[self.project.pk]),
            f'/project/{self.project.pk}/datasets/',
        )
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(
            self.client.get(reverse('project_dataset_list', args=[self.project.pk])).status_code,
            200,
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

    def test_dataset_of_another_project_is_404(self):
        other = make_entity(meta=valid_project_meta(name='Other'))
        bind(self.editor, other, 'Editor', 3)
        url = reverse('project_dataset_update', args=[other.pk, self.dataset.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {}).status_code, 404)

    def test_404_comes_before_the_permission_check(self):
        other = make_entity(meta=valid_project_meta(name='Other'))
        stranger = User.objects.create_user(username='nobody', password='pass')
        self.client.force_login(stranger)
        url = reverse('project_dataset_update', args=[other.pk, self.dataset.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_non_dataset_entity_is_404(self):
        for entity in (self.model, self.run, self.model_run):
            url = reverse('project_dataset_update', args=[self.project.pk, entity.pk])
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_non_project_in_project_slot_is_404(self):
        url = reverse('project_dataset_update', args=[self.run.pk, self.dataset.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_dataset_with_no_produced_edge_is_404(self):
        EntityRelationship.objects.filter(target=self.dataset, label='produced').delete()
        # Still reachable through some other edge, so it stays in downstream(project).
        EntityRelationship.objects.create(
            source=self.model_run, target=self.dataset, label='_contains'
        )
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.post(self.url, {}).status_code, 404)

    def test_dataset_whose_model_run_has_no_performs_edge_is_404(self):
        EntityRelationship.objects.filter(target=self.model_run, label='performs').delete()
        EntityRelationship.objects.create(
            source=self.model, target=self.model_run, label='_contains'
        )
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.post(self.url, {}).status_code, 404)

    def test_dataset_whose_model_is_required_by_no_run_is_404(self):
        EntityRelationship.objects.filter(target=self.model, label='requires').delete()
        EntityRelationship.objects.create(
            source=self.run, target=self.model, label='_contains'
        )
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.post(self.url, {}).status_code, 404)

    def test_produced_edge_from_a_non_model_run_is_not_used(self):
        EntityRelationship.objects.filter(target=self.dataset, label='produced').delete()
        EntityRelationship.objects.create(
            source=self.model, target=self.dataset, label='produced'
        )
        EntityRelationship.objects.create(
            source=self.model_run, target=self.dataset, label='_contains'
        )
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_a_dataset_outside_the_project_tree_is_404(self):
        orphan = make_entity(kind='dataset', meta=valid_dataset_meta(name='Orphan'))
        url = reverse('project_dataset_update', args=[self.project.pk, orphan.pk])
        self.assertEqual(self.client.get(url).status_code, 404)


class ProjectDatasetUpdateGetTest(DatasetUpdateTestBase):
    def test_get_renders_every_dataset_schema_field(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertEqual(len(response.context['fields']), len(DatasetSchema.model_fields))
        by_name = {f.name: f for f in response.context['fields']}
        for group in ('registration_author', 'temporal_info', 'spatial_info', 'source_code'):
            self.assertEqual(by_name[group].widget, 'group', group)
        for name in (
            'weather_years', 'model_years', 'units', 'scenarios', 'sensitivities',
            'relevant_links',
        ):
            self.assertEqual(by_name[name].widget, 'list', name)
        self.assertEqual(by_name['location'].widget, 'dict')
        self.assertEqual(by_name['other'].widget, 'dict')
        body = response.content.decode()
        for name in (
            'name', 'display_name', 'description', 'version', 'hash_value', 'previous_version',
            'data_format', 'schema_info', 'comments', 'resource_url',
            'registration_author.email', 'registration_author.first_name',
            'registration_author.last_name', 'registration_author.organization',
            'temporal_info.extent', 'temporal_info.fidelity', 'temporal_info.other',
            'spatial_info.extent', 'spatial_info.fidelity', 'spatial_info.other',
            'source_code.location', 'source_code.branch', 'source_code.tag',
            'source_code.image',
        ):
            self.assertIn(f'name="{name}"', body, name)
        for name in (
            'weather_years', 'model_years', 'units', 'scenarios', 'sensitivities',
            'relevant_links', 'location', 'other', 'temporal_info.other',
            'spatial_info.other',
        ):
            self.assertRegex(body, rf'<textarea[^>]*name="{re.escape(name)}"', name)

    def test_get_prefills_values(self):
        body = self.client.get(self.url).content.decode()
        for text in (
            'Load profile', 'abc123', 'parquet', 's3://data', 'ann@example.org', 'CONUS',
            'EPSG:4326', 'https://example.org/repo.git', 'repo:1', '2007', '2040', 'MWh',
            'https://example.org/b', 'registered', 'keep',
        ):
            self.assertIn(text, body, text)

    def test_cancel_goes_to_the_dataset_detail_through_the_full_ancestry(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['cancel_url'], self.detail_url)
        self.assertEqual(
            self.detail_url,
            f'/project/{self.project.pk}/runs/{self.run.pk}/models/{self.model.pk}'
            f'/model-runs/{self.model_run.pk}/datasets/{self.dataset.pk}/',
        )

    def test_breadcrumbs(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['breadcrumbs'], [
            ('Project Space', reverse('project_space')),
            ('Projects', reverse('project_list')),
            (f'Project [{self.project.name}]', reverse('project_overview', args=[self.project.pk])),
            ('Datasets', reverse('project_dataset_list', args=[self.project.pk])),
            (f'Dataset [{self.dataset.name}]', self.detail_url),
            ('Update', None),
        ])

    def test_sidebar_uses_the_project_and_highlights_datasets(self):
        response = self.client.get(self.url)
        body = response.content.decode()
        self.assertEqual(response.context['sidebar_entity'], self.project)
        self.assertNotIn(f'/project/{self.dataset.pk}/', body)
        datasets_link = re.search(
            rf'<a href="/project/{self.project.pk}/datasets/" class="nav-link ([^"]*)"', body
        )
        self.assertIsNotNone(datasets_link)
        self.assertIn('active', datasets_link.group(1))
        overview_link = re.search(
            rf'<a href="/project/{self.project.pk}/overview/" class="nav-link ([^"]*)"', body
        )
        self.assertNotIn('active', overview_link.group(1))

    def test_datasets_sidebar_item_is_active_on_the_dataset_detail_page(self):
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, 200)
        datasets_link = re.search(
            rf'<a href="/project/{self.project.pk}/datasets/" class="nav-link ([^"]*)"',
            response.content.decode(),
        )
        self.assertIsNotNone(datasets_link)
        self.assertIn('active', datasets_link.group(1))


class ProjectDatasetUpdateAncestryTest(DatasetUpdateTestBase):
    def test_model_required_by_two_runs_redirects_to_the_lowest_pk_run(self):
        run_two = make_run(self.project, meta=SECOND_RUN_META)
        EntityRelationship.objects.create(source=run_two, target=self.model, label='requires')
        self.assertGreater(run_two.pk, self.run.pk)
        self.assertEqual(self.client.get(self.url).context['cancel_url'], self.detail_url)
        review = self.review_response(description='Edited')
        response = self.apply_post(review.context['proposed_json'])
        self.assertRedirects(response, self.detail_url, fetch_redirect_response=False)
        self.assertIn(f'/runs/{self.run.pk}/', response['Location'])

    def test_lowest_pk_run_wins_even_when_the_higher_run_was_linked_first(self):
        run_two = make_run(self.project, meta=SECOND_RUN_META)
        EntityRelationship.objects.filter(target=self.model, label='requires').delete()
        EntityRelationship.objects.create(source=run_two, target=self.model, label='requires')
        EntityRelationship.objects.create(source=self.run, target=self.model, label='requires')
        self.assertEqual(self.client.get(self.url).context['cancel_url'], self.detail_url)

    def test_each_dataset_redirects_to_its_own_chain_within_one_project(self):
        run_two = make_run(self.project, meta=SECOND_RUN_META)
        model_two = make_model(run_two)
        model_run_two = make_model_run(model_two, valid_model_run_meta(name='Second run'))
        meta_two = valid_dataset_meta(name='Second dataset')
        dataset_two = make_dataset(model_run_two, meta_two)
        # A second dataset under the first chain too.
        meta_three = valid_dataset_meta(name='Third dataset')
        dataset_three = make_dataset(self.model_run, meta_three)
        cases = (
            (self.dataset, self.meta, (self.run, self.model, self.model_run)),
            (dataset_two, meta_two, (run_two, model_two, model_run_two)),
            (dataset_three, meta_three, (self.run, self.model, self.model_run)),
        )
        for dataset, meta, (run, model, model_run) in cases:
            url = reverse('project_dataset_update', args=[self.project.pk, dataset.pk])
            detail = self.detail_for(run, model, model_run, dataset)
            self.assertEqual(self.client.get(url).context['cancel_url'], detail)
            review = self.client.post(url, {
                **post_from_fields(build_entity_form_fields(meta, DatasetSchema)),
                'fingerprint': metadata_fingerprint(meta),
                'action': 'review',
                'comments': f'Edited {dataset.pk}',
            })
            self.assertEqual(review.context['mode'], 'review')
            response = self.client.post(url, {
                'action': 'apply',
                'fingerprint': metadata_fingerprint(meta),
                'proposed_json': review.context['proposed_json'],
            })
            self.assertRedirects(response, detail, fetch_redirect_response=False)
            self.assertEqual(stored_metadata(dataset)['comments'], f'Edited {dataset.pk}')

    def test_the_detail_page_the_update_returns_to_resolves(self):
        run_two = make_run(self.project, meta=SECOND_RUN_META)
        EntityRelationship.objects.create(source=run_two, target=self.model, label='requires')
        response = self.client.get(self.client.get(self.url).context['cancel_url'])
        self.assertEqual(response.status_code, 200)


class ProjectDatasetUpdateDistractorTest(DatasetUpdateTestBase):
    """Look-alike entities in the project with LOWER pks than the tested chain.

    Each distractor is created before the chain under test, so an ``order_by('pk').first()`` would
    pick it the moment the relationship filter that excludes it is removed.
    """

    def setUp(self):
        super().setUp()
        # Distractor chain X: its own run, model, model run and dataset, in the same project.
        self.run_x = make_run(self.project, meta=dict(SECOND_RUN_META, name='Run X'))
        self.model_x = make_model(self.run_x, valid_model_meta(name='Model X'))
        self.model_run_x = make_model_run(self.model_x, valid_model_run_meta(name='MR X'))
        self.dataset_x = make_dataset(self.model_run_x, valid_dataset_meta(name='Dataset X'))
        # A model that will perform the tested model run but that no project run requires.
        self.model_lo = make_model(self.run_x, valid_model_meta(name='Model Lo'))
        EntityRelationship.objects.filter(target=self.model_lo, label='requires').delete()
        EntityRelationship.objects.create(source=self.model_x, target=self.model_lo, label='_contains')
        # The chain under test.
        self.run_b = make_run(self.project, meta=dict(SECOND_RUN_META, name='Run B'))
        self.model_b = make_model(self.run_b, valid_model_meta(name='Model B'))
        self.model_run_b = make_model_run(self.model_b, valid_model_run_meta(name='MR B'))
        self.dataset_b = make_dataset(self.model_run_b, valid_dataset_meta(name='Dataset B'))
        self.url_b = reverse('project_dataset_update', args=[self.project.pk, self.dataset_b.pk])
        self.detail_b = self.detail_for(self.run_b, self.model_b, self.model_run_b, self.dataset_b)

    def test_the_distractors_really_have_lower_pks(self):
        for distractor in (self.run, self.run_x, self.model_x, self.model_lo, self.model_run_x):
            self.assertLess(distractor.pk, self.model_run_b.pk)
        self.assertLess(self.run_x.pk, self.run_b.pk)
        self.assertLess(self.model_x.pk, self.model_b.pk)
        self.assertLess(self.model_lo.pk, self.model_b.pk)
        self.assertLess(self.model_run_x.pk, self.model_run_b.pk)

    def test_a_run_requiring_a_different_model_is_not_used(self):
        # run_x and the base run have lower pks but require other models.
        self.assertEqual(self.client.get(self.url_b).context['cancel_url'], self.detail_b)

    def test_a_model_run_producing_another_dataset_is_not_used(self):
        # model_run_x and the base model run have lower pks but produce other datasets.
        self.assertEqual(self.client.get(self.url_b).context['cancel_url'], self.detail_b)

    def test_a_model_performing_another_model_run_is_not_used(self):
        # model_x and the base model have lower pks but perform other model runs.
        self.assertEqual(self.client.get(self.url_b).context['cancel_url'], self.detail_b)

    def test_a_performing_model_without_a_project_run_is_skipped(self):
        # model_lo performs the tested model run and has the lowest pk of its performers, but no
        # project run requires it, so the chain continues with the next performer.
        EntityRelationship.objects.create(source=self.model_lo, target=self.model_run_b, label='performs')
        self.assertEqual(self.client.get(self.url_b).context['cancel_url'], self.detail_b)

    def test_lowest_pk_performing_model_with_a_project_run_is_used(self):
        model_hi = make_model(self.run_b, valid_model_meta(name='Model Hi'))
        self.assertGreater(model_hi.pk, self.model_b.pk)
        # The higher-pk performer is linked to the model run first.
        EntityRelationship.objects.filter(target=self.model_run_b, label='performs').delete()
        EntityRelationship.objects.create(source=model_hi, target=self.model_run_b, label='performs')
        EntityRelationship.objects.create(source=self.model_b, target=self.model_run_b, label='performs')
        self.assertEqual(self.client.get(self.url_b).context['cancel_url'], self.detail_b)


class ProjectDatasetUpdateScopingTest(DatasetUpdateTestBase):
    """Foreign entities with LOWER pks than the in-project chain: only the project scoping keeps them out."""

    def setUp(self):
        super().setUp()
        # Created before the chain below, so every foreign pk is lower than every pk under self.project.
        self.other_project = make_entity(meta=valid_project_meta(name='Other'))
        self.foreign_run = make_run(self.other_project, meta=SECOND_RUN_META)
        self.foreign_model = make_model(self.foreign_run)
        self.foreign_model_run = make_model_run(self.foreign_model, valid_model_run_meta(name='Foreign MR'))
        # In the project (reachable from a model) but performed by no model: it has no chain.
        self.orphan_model_run = make_entity(kind='model_run', meta=valid_model_run_meta(name='Orphan MR'))
        EntityRelationship.objects.create(source=self.model, target=self.orphan_model_run, label='_contains')
        self.run_b = make_run(self.project, meta=dict(SECOND_RUN_META, name='Run B'))
        self.model_b = make_model(self.run_b, valid_model_meta(name='Model B'))
        self.model_run_b = make_model_run(self.model_b, valid_model_run_meta(name='Run B MR'))
        self.meta_b = valid_dataset_meta(name='Dataset B')
        self.dataset_b = make_dataset(self.model_run_b, self.meta_b)
        self.url_b = reverse('project_dataset_update', args=[self.project.pk, self.dataset_b.pk])
        self.detail_b = self.detail_for(self.run_b, self.model_b, self.model_run_b, self.dataset_b)

    def test_the_foreign_entities_really_have_lower_pks(self):
        for foreign in (self.foreign_model_run, self.orphan_model_run):
            self.assertLess(foreign.pk, self.model_run_b.pk)
        for foreign in (self.foreign_run, self.foreign_model):
            self.assertLess(foreign.pk, self.run_b.pk)
            self.assertLess(foreign.pk, self.model_b.pk)

    def test_a_run_of_another_project_requiring_the_model_is_ignored(self):
        EntityRelationship.objects.create(source=self.foreign_run, target=self.model_b, label='requires')
        self.assertEqual(self.client.get(self.url_b).context['cancel_url'], self.detail_b)

    def test_a_performing_model_of_another_project_is_ignored(self):
        EntityRelationship.objects.create(source=self.foreign_model, target=self.model_run_b, label='performs')
        self.assertEqual(self.client.get(self.url_b).context['cancel_url'], self.detail_b)

    def test_both_foreign_links_together_are_ignored(self):
        EntityRelationship.objects.create(source=self.foreign_run, target=self.model_b, label='requires')
        EntityRelationship.objects.create(source=self.foreign_model, target=self.model_run_b, label='performs')
        self.assertEqual(self.client.get(self.url_b).context['cancel_url'], self.detail_b)

    def test_a_dataset_whose_only_model_is_foreign_is_404(self):
        EntityRelationship.objects.filter(target=self.model_run_b, label='performs').delete()
        EntityRelationship.objects.create(source=self.model_b, target=self.model_run_b, label='_contains')
        EntityRelationship.objects.create(source=self.foreign_model, target=self.model_run_b, label='performs')
        self.assertEqual(self.client.get(self.url_b).status_code, 404)

    def test_a_dataset_whose_only_run_is_foreign_is_404(self):
        EntityRelationship.objects.filter(target=self.model_b, label='requires').delete()
        EntityRelationship.objects.create(source=self.run_b, target=self.model_b, label='_contains')
        EntityRelationship.objects.create(source=self.foreign_run, target=self.model_b, label='requires')
        self.assertEqual(self.client.get(self.url_b).status_code, 404)

    def test_a_lower_pk_producer_in_another_project_does_not_cause_a_404(self):
        EntityRelationship.objects.create(
            source=self.foreign_model_run, target=self.dataset_b, label='produced'
        )
        self.assertLess(self.foreign_model_run.pk, self.model_run_b.pk)
        self.assertEqual(self.client.get(self.url_b).context['cancel_url'], self.detail_b)
        review = self.client.post(self.url_b, {
            **post_from_fields(build_entity_form_fields(self.meta_b, DatasetSchema)),
            'fingerprint': metadata_fingerprint(self.meta_b),
            'action': 'review',
            'comments': 'Edited B',
        })
        response = self.client.post(self.url_b, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(self.meta_b),
            'proposed_json': review.context['proposed_json'],
        })
        self.assertRedirects(response, self.detail_b, fetch_redirect_response=False)

    def test_a_lower_pk_producer_in_the_project_without_a_chain_does_not_cause_a_404(self):
        EntityRelationship.objects.create(
            source=self.orphan_model_run, target=self.dataset_b, label='produced'
        )
        self.assertLess(self.orphan_model_run.pk, self.model_run_b.pk)
        self.assertEqual(self.client.get(self.url_b).context['cancel_url'], self.detail_b)

    def test_a_dataset_whose_only_producer_has_no_chain_is_404(self):
        EntityRelationship.objects.filter(target=self.dataset_b, label='produced').delete()
        EntityRelationship.objects.create(
            source=self.orphan_model_run, target=self.dataset_b, label='produced'
        )
        self.assertEqual(self.client.get(self.url_b).status_code, 404)

    def test_several_producers_resolve_through_the_lowest_pk_model_run(self):
        run_lo = make_run(self.project, meta=dict(SECOND_RUN_META, name='Run Lo'))
        model_lo = make_model(run_lo, valid_model_meta(name='Model Lo'))
        mr_lo = make_model_run(model_lo, valid_model_run_meta(name='MR Lo'))
        run_hi = make_run(self.project, meta=dict(SECOND_RUN_META, name='Run Hi'))
        model_hi = make_model(run_hi, valid_model_meta(name='Model Hi'))
        mr_hi = make_model_run(model_hi, valid_model_run_meta(name='MR Hi'))
        self.assertLess(mr_lo.pk, mr_hi.pk)
        shared = make_entity(kind='dataset', meta=valid_dataset_meta(name='Shared'))
        # The higher-pk producer is linked first, so edge order cannot be what decides.
        EntityRelationship.objects.create(source=mr_hi, target=shared, label='produced')
        EntityRelationship.objects.create(source=mr_lo, target=shared, label='produced')
        url = reverse('project_dataset_update', args=[self.project.pk, shared.pk])
        self.assertEqual(
            self.client.get(url).context['cancel_url'],
            self.detail_for(run_lo, model_lo, mr_lo, shared),
        )


class ProjectDatasetUntouchedRoundTripTest(DatasetUpdateTestBase):
    """An untouched submit changes nothing, whatever optional groups the stored dataset lacks."""

    # (label, mutation, stored value is valid for the schema)
    VARIANTS = (
        ('no temporal_info', lambda meta: meta.pop('temporal_info'), True),
        ('no spatial_info', lambda meta: meta.pop('spatial_info'), True),
        ('no previous_version', lambda meta: meta.pop('previous_version'), True),
        ('null previous_version', lambda meta: meta.update(previous_version=None), True),
        ('empty source_code', lambda meta: meta.update(source_code={}), True),
        ('null temporal_info', lambda meta: meta.update(temporal_info=None), False),
        ('null spatial_info', lambda meta: meta.update(spatial_info=None), False),
        ('null source_code', lambda meta: meta.update(source_code=None), False),
        ('no source_code', lambda meta: meta.pop('source_code'), False),
    )

    def test_the_form_reads_every_variant_back_unchanged(self):
        for label, mutate, _ in self.VARIANTS:
            with self.subTest(label):
                meta = valid_dataset_meta()
                mutate(meta)
                fields = build_entity_form_fields(meta, DatasetSchema)
                self.assertEqual(
                    read_entity_form_submission(meta, DatasetSchema, post_from_fields(fields)), meta
                )

    def test_untouched_review_never_writes(self):
        for label, mutate, valid in self.VARIANTS:
            with self.subTest(label):
                meta = valid_dataset_meta()
                mutate(meta)
                version = EntityVersion.objects.get(entity=self.dataset, is_current=True)
                version.metadata = meta
                version.save()
                response = self.client.post(self.url, self.form_post(meta=meta))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context['mode'], 'edit')
                if valid:
                    self.assertIn('No changes to apply.', message_texts(response))
                    self.assertFalse(response.context['errors'])
                else:
                    # The stored value breaks the schema, so the untouched form reports it instead.
                    self.assertTrue(response.context['errors'])
                self.assertEqual(stored_metadata(self.dataset), meta)


class ProjectDatasetUpdateReviewTest(DatasetUpdateTestBase):
    def test_untouched_review_changes_nothing(self):
        response = self.review_response()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertIn('No changes to apply.', message_texts(response))
        self.assertEqual(stored_metadata(self.dataset), self.meta)

    def test_edit_apply_redirects_to_the_detail_and_records_the_editor(self):
        review = self.client.post(self.url, self.form_post(
            model_years='2030\n2040\n2050',
            location='{"bucket": "s3://other", "path": {"dir": "x"}}',
            extra={'temporal_info.fidelity': 'daily'},
        ))
        self.assertEqual(review.status_code, 200)
        self.assertEqual(review.context['mode'], 'review')
        fields = {row['field'] for row in review.context['plan']['change_summary']}
        self.assertTrue({'model_years', 'location', 'temporal_info'} <= fields, fields)
        self.assertEqual(stored_metadata(self.dataset), self.meta)

        proposed_json = review.context['proposed_json']
        proposed = json.loads(proposed_json)
        self.assertEqual(proposed['model_years'], [2030, 2040, 2050])
        self.assertTrue(all(isinstance(y, int) for y in proposed['model_years']))
        self.assertEqual(proposed['location'], {'bucket': 's3://other', 'path': {'dir': 'x'}})
        self.assertEqual(proposed['temporal_info']['fidelity'], 'daily')
        self.assertEqual(proposed['temporal_info']['extent'], '2030')
        self.assertEqual(proposed['temporal_info']['other'], {'tz': 'UTC'})
        self.assertEqual(proposed['weather_years'], [2007, 2012])
        self.assertEqual(proposed['spatial_info'], self.meta['spatial_info'])
        self.assertEqual(proposed['registration_author'], self.meta['registration_author'])
        self.assertEqual(proposed['other'], {'note': 'keep'})

        response = self.apply_post(proposed_json, confirm=True)
        self.assertRedirects(response, self.detail_url, fetch_redirect_response=False)
        self.assertEqual(stored_metadata(self.dataset), proposed)
        version = EntityVersion.objects.get(entity=self.dataset, is_current=True)
        self.assertEqual(version.updated_by, self.editor)
        self.assertIn('Dataset "Load Profile" updated.', message_texts(response))

    def test_other_dict_and_string_lists_are_editable(self):
        review = self.review_response(
            other='{"note": "changed", "n": 3}',
            units='MW',
            relevant_links='https://example.org/z',
        )
        self.assertEqual(review.context['mode'], 'review')
        self.apply_post(review.context['proposed_json'], confirm=True)
        stored = stored_metadata(self.dataset)
        self.assertEqual(stored['other'], {'note': 'changed', 'n': 3})
        self.assertEqual(stored['units'], ['MW'])
        self.assertEqual(stored['relevant_links'], ['https://example.org/z'])

    def test_rename_syncs_the_entity_name_and_keeps_the_relationships(self):
        task = make_entity(kind='task', meta={'name': 'T'})
        EntityRelationship.objects.create(source=self.dataset, target=task, label='used')
        review = self.review_response(name='Renamed')
        self.apply_post(review.context['proposed_json'], confirm=True)
        self.dataset.refresh_from_db()
        self.assertEqual(self.dataset.name, 'Renamed')
        self.assertTrue(
            EntityRelationship.objects.filter(
                source=self.dataset, target=task, label='used'
            ).exists()
        )
        self.assertTrue(
            EntityRelationship.objects.filter(
                source=self.model_run, target=self.dataset, label='produced'
            ).exists()
        )

    def test_key_field_edit_needs_the_confirm_tick(self):
        # A dataset is In Progress from creation, so a Key Non-structural edit is a warning.
        review = self.review_response(version='v4')
        self.assertTrue(review.context['needs_confirm'])
        self.assertTrue(review.context['can_apply'])
        refused = self.apply_post(review.context['proposed_json'])
        self.assertEqual(refused.status_code, 200)
        self.assertEqual(stored_metadata(self.dataset), self.meta)
        accepted = self.apply_post(review.context['proposed_json'], confirm=True)
        self.assertEqual(accepted.status_code, 302)
        self.assertEqual(stored_metadata(self.dataset)['version'], 'v4')

    def test_no_impact_warnings_for_a_dataset(self):
        review = self.review_response(description='Edited')
        self.assertEqual(review.context['plan']['impacts'], [])
        self.assertTrue(review.context['can_apply'])

    def test_invalid_input_rerenders_with_errors_and_writes_nothing(self):
        cases = {
            'location not json': {'location': 'not json'},
            'other not json': {'other': 'not json'},
            'location a list': {'location': '[1, 2]'},
            'model_years not numeric': {'model_years': '2030\nabc'},
            'weather_years not numeric': {'weather_years': '20.5x'},
            'blank author email': {'registration_author.email': ''},
            'bad author email': {'registration_author.email': 'nope'},
        }
        for label, overrides in cases.items():
            response = self.review_response(**overrides)
            self.assertEqual(response.status_code, 200, label)
            self.assertEqual(response.context['mode'], 'edit', label)
            self.assertTrue(response.context['errors'], label)
            self.assertEqual(stored_metadata(self.dataset), self.meta, label)

    def test_blank_version_is_valid_because_the_schema_requires_only_the_key(self):
        review = self.review_response(version='')
        self.assertEqual(review.context['mode'], 'review')
        self.apply_post(review.context['proposed_json'], confirm=True)
        self.assertEqual(stored_metadata(self.dataset)['version'], '')

    def test_blank_name_is_refused_and_nothing_is_written(self):
        for blank in ('', '   '):
            response = self.review_response(name=blank)
            self.assertEqual(response.status_code, 200, blank)
            self.assertEqual(response.context['mode'], 'edit', blank)
            self.assertIn("Field 'name': must not be blank.", response.context['errors'], blank)
            self.assertEqual(stored_metadata(self.dataset), self.meta, blank)
            self.dataset.refresh_from_db()
            self.assertEqual(self.dataset.name, 'Load Profile', blank)

    def test_a_blank_name_posted_straight_to_apply_is_refused_too(self):
        response = self.apply_post(json.dumps(valid_dataset_meta(name='  ')))
        self.assertEqual(response.context['mode'], 'edit')
        self.assertIn("Field 'name': must not be blank.", response.context['errors'])
        self.assertEqual(stored_metadata(self.dataset), self.meta)
        self.dataset.refresh_from_db()
        self.assertEqual(self.dataset.name, 'Load Profile')

    def test_rerender_keeps_the_attempted_values_and_the_error(self):
        response = self.review_response(model_years='2030\nabc', location='not json')
        body = response.content.decode()
        self.assertEqual(response.context['mode'], 'edit')
        self.assertIn('abc', body)
        self.assertIn('not json', body)
        self.assertTrue(response.context['errors'])

    def test_invalid_apply_writes_nothing(self):
        for key in ('version', 'scenarios', 'source_code', 'registration_author', 'location'):
            missing = valid_dataset_meta()
            del missing[key]
            response = self.apply_post(json.dumps(missing))
            self.assertEqual(response.status_code, 200, key)
            self.assertEqual(response.context['mode'], 'edit', key)
            self.assertTrue(response.context['errors'], key)
            self.assertEqual(stored_metadata(self.dataset), self.meta, key)

    def test_stale_fingerprint_is_refused_on_review_and_apply(self):
        data = self.form_post(description='Edited')
        review = self.review_response(description='Edited')
        changed = dict(self.meta, description='Changed elsewhere')
        EntityVersion.objects.filter(entity=self.dataset).update(metadata=changed)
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
            self.assertEqual(stored_metadata(self.dataset), changed)


class ProjectDatasetUpdateGscTest(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.project = make_entity(family='gsc', meta=valid_project_meta(name='IP'))
        self.run = make_entity(family='gsc', kind='project_run', meta={
            'name': 'IR', 'scheduled_start': '2026-02-01', 'scheduled_end': '2026-12-01',
        })
        EntityRelationship.objects.create(source=self.project, target=self.run, label='runs')
        self.model = make_model(self.run, family='gsc')
        self.model_run = make_model_run(
            self.model, valid_model_run_meta(name='IMR'), family='gsc'
        )
        self.meta = valid_dataset_meta(name='IDS')
        self.dataset = make_dataset(self.model_run, self.meta, family='gsc')
        self.editor = User.objects.create_user(username='ed', password='pass')
        bind(self.editor, self.project, 'Editor', 3)
        self.client.force_login(self.editor)
        self.url = reverse('project_dataset_update', args=[self.project.pk, self.dataset.pk])

    def test_gsc_dataset_renders_with_the_family_labels(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        crumbs = response.context['breadcrumbs']
        self.assertEqual(crumbs[-3], ('Datasets', reverse('project_dataset_list', args=[self.project.pk])))
        self.assertEqual(crumbs[-2][0], f'Dataset [{self.dataset.name}]')
        self.assertEqual(crumbs[-1], ('Update', None))
        self.assertEqual(response.context['label'], 'Dataset')

    def test_gsc_dataset_validates_and_applies(self):
        bad = self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': json.dumps({'name': 'IDS'}),
        })
        self.assertEqual(bad.context['mode'], 'edit')
        self.assertTrue(bad.context['errors'])
        self.assertEqual(stored_metadata(self.dataset), self.meta)

        proposed = valid_dataset_meta(name='IDS', comments='Edited')
        response = self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': json.dumps(proposed),
        })
        self.assertRedirects(
            response,
            reverse(
                'project_dataset_detail',
                args=[self.project.pk, self.run.pk, self.model.pk, self.model_run.pk,
                      self.dataset.pk],
            ),
            fetch_redirect_response=False,
        )
        self.assertEqual(stored_metadata(self.dataset)['comments'], 'Edited')


class ProjectDatasetUpdateEmbedTest(DatasetUpdateTestBase):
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
        self.assertEqual(stored_metadata(self.dataset)['description'], 'Embedded')

    def test_plain_page_is_not_framable_from_other_origins(self):
        response = self.client.get(self.url)
        self.assertNotEqual(response.get('X-Frame-Options'), 'SAMEORIGIN')


class DatasetApplyUpdateTest(DatasetUpdateTestBase):
    """The update form and the pipeline drawer apply through `apply_update`, with the same validator."""

    def test_project_level_editor_applies_a_dataset_change(self):
        result = apply_update(self.dataset, valid_dataset_meta(comments='From the drawer'), self.editor)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(stored_metadata(self.dataset)['comments'], 'From the drawer')

    def test_invalid_metadata_is_refused_and_writes_nothing(self):
        invalid = valid_dataset_meta()
        del invalid['version']
        result = apply_update(self.dataset, invalid, self.editor)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, 'invalid')
        self.assertEqual(stored_metadata(self.dataset), self.meta)
