import json
from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from pipes.access.models import AccessRole, UserResourceBinding
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.models import Family
from django.contrib.contenttypes.models import ContentType

User = get_user_model()


def make_entity(kind='project', name='E', metadata=None):
    e = Entity.objects.create(family='default', kind=kind, name=name)
    EntityVersion.objects.create(
        entity=e, version=1,
        metadata=metadata or {'name': name},
        is_current=True,
    )
    return e


def bind_editor(user, entity):
    role, _ = AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3})
    ct = ContentType.objects.get_for_model(Entity)
    UserResourceBinding.objects.create(
        user=user, content_type=ct, object_id=entity.pk, role=role
    )


def add_model_run_below(run):
    """A model with a model run under `run`, so the run (and its project) are In Progress."""
    model = make_entity(kind='model', name='ProgM', metadata={'name': 'ProgM'})
    model_run = make_entity(kind='model_run', name='ProgMR', metadata={'name': 'ProgMR'})
    EntityRelationship.objects.create(source=run, target=model, label='requires')
    EntityRelationship.objects.create(source=model, target=model_run, label='performs')


def ensure_default_family():
    Family.objects.get_or_create(
        name='default',
        defaults={
            'display_name': 'Default',
            'validator': 'pipes.family.contrib.default.validators.DefaultValidator',
        }
    )


class ImpactAnalyzeAPITest(TestCase):
    def setUp(self):
        ensure_default_family()
        self.user = User.objects.create_user(username='ed', password='pass', email='ed@x.com')
        self.project = make_entity(
            kind='project', name='P',
            metadata={'name': 'P', 'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01'},
        )
        bind_editor(self.user, self.project)
        self.client.login(username='ed', password='pass')

    def test_returns_200_with_no_impacts(self):
        resp = self.client.post(
            reverse('api_pipeline_impact', args=[self.project.pk]),
            data=json.dumps({'proposed_changes': {'scheduled_end': '2028-01-01'}}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['entity_id'], self.project.pk)
        self.assertTrue(data['can_apply'])
        self.assertEqual(data['impacts'], [])

    def test_underscore_only_changes_yield_an_empty_summary(self):
        resp = self.client.post(
            reverse('api_pipeline_impact', args=[self.project.pk]),
            data=json.dumps({'proposed_changes': {'_entity_pk': 5, '_kind_label': 'x'}}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['change_summary'], [])

    def test_returns_403_for_viewer(self):
        viewer = User.objects.create_user(username='v', password='pass', email='v@x.com')
        role, _ = AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.project.pk, role=role
        )
        self.client.login(username='v', password='pass')
        resp = self.client.post(
            reverse('api_pipeline_impact', args=[self.project.pk]),
            data=json.dumps({'proposed_changes': {'scheduled_end': '2028-01-01'}}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 403)

    def test_returns_warning_when_child_out_of_range(self):
        run = make_entity(
            kind='project_run', name='Run',
            metadata={'name': 'Run', 'scheduled_start': '2026-03-01', 'scheduled_end': '2026-12-01'},
        )
        EntityRelationship.objects.create(source=self.project, target=run, label='runs')
        add_model_run_below(run)  # In Progress: date rules fire only then
        resp = self.client.post(
            reverse('api_pipeline_impact', args=[self.project.pk]),
            data=json.dumps({'proposed_changes': {'scheduled_end': '2026-11-01'}}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(len(data['impacts']), 1)
        self.assertEqual(data['impacts'][0]['impact'], 'warning')
        self.assertTrue(data['can_apply'])  # warnings don't block

    def test_ifac_project_uses_default_date_policies(self):
        """IFAC has no policies module; it falls back to Default's, so downstream dates are checked."""
        Family.objects.get_or_create(
            name='ifac',
            defaults={
                'display_name': 'IFAC',
                'validator': 'pipes.family.contrib.ifac.validators.IfacValidator',
            },
        )
        project = Entity.objects.create(family='ifac', kind='project', name='IP')
        EntityVersion.objects.create(
            entity=project, version=1, is_current=True,
            metadata={'name': 'IP', 'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01'},
        )
        run = Entity.objects.create(family='ifac', kind='project_run', name='IRun')
        EntityVersion.objects.create(
            entity=run, version=1, is_current=True,
            metadata={'name': 'IRun', 'scheduled_start': '2026-03-01', 'scheduled_end': '2026-12-01'},
        )
        EntityRelationship.objects.create(source=project, target=run, label='runs')
        add_model_run_below(run)  # In Progress: date rules fire only then
        bind_editor(self.user, project)
        resp = self.client.post(
            reverse('api_pipeline_impact', args=[project.pk]),
            data=json.dumps({'proposed_changes': {'scheduled_end': '2026-11-01'}}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        impacts = resp.json()['impacts']
        self.assertEqual(len(impacts), 1)
        self.assertEqual(impacts[0]['impact'], 'warning')


class ImpactApplyAPITest(TestCase):
    def setUp(self):
        ensure_default_family()
        self.user = User.objects.create_user(username='ed2', password='pass', email='ed2@x.com')
        self.project = make_entity(
            kind='project', name='Proj',
            metadata={
                'name': 'Proj', 'title': '', 'description': '',
                'owner': {'first_name': 'Alice', 'last_name': 'Smith', 'email': 'alice@x.com', 'organization': 'NLR'},
                'assumptions': [], 'requirements': [], 'scenarios': [],
                'sensitivities': [], 'milestones': [],
                'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01',
            },
        )
        bind_editor(self.user, self.project)
        self.client.login(username='ed2', password='pass')

    def test_apply_mutates_metadata_in_place(self):
        new_meta = dict(self.project.current_version.metadata)
        new_meta['scheduled_end'] = '2028-01-01'
        resp = self.client.post(
            reverse('api_pipeline_apply', args=[self.project.pk]),
            data=json.dumps({'metadata': new_meta}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.project.refresh_from_db()
        self.assertEqual(
            self.project.current_version.metadata['scheduled_end'], '2028-01-01'
        )

    def test_apply_records_updated_by_on_the_version(self):
        new_meta = dict(self.project.current_version.metadata)
        new_meta['scheduled_end'] = '2028-01-01'
        resp = self.client.post(
            reverse('api_pipeline_apply', args=[self.project.pk]),
            data=json.dumps({'metadata': new_meta}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            EntityVersion.objects.get(entity=self.project, is_current=True).updated_by, self.user
        )

    def test_apply_drops_ui_only_underscore_keys(self):
        new_meta = dict(self.project.current_version.metadata)
        new_meta['scheduled_end'] = '2028-01-01'
        new_meta['_entity_pk'] = 5
        new_meta['_kind_label'] = 'x'
        resp = self.client.post(
            reverse('api_pipeline_apply', args=[self.project.pk]),
            data=json.dumps({'metadata': new_meta}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        stored = EntityVersion.objects.get(entity=self.project, is_current=True).metadata
        self.assertEqual(stored['scheduled_end'], '2028-01-01')
        self.assertNotIn('_entity_pk', stored)
        self.assertNotIn('_kind_label', stored)

    def test_apply_syncs_entity_name(self):
        new_meta = dict(self.project.current_version.metadata)
        new_meta['name'] = 'Proj Renamed'
        resp = self.client.post(
            reverse('api_pipeline_apply', args=[self.project.pk]),
            data=json.dumps({'metadata': new_meta}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, 'Proj Renamed')

    def test_apply_returns_403_for_viewer(self):
        viewer = User.objects.create_user(username='vv', password='pass', email='vv@x.com')
        role, _ = AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=viewer, content_type=ct, object_id=self.project.pk, role=role
        )
        self.client.login(username='vv', password='pass')
        resp = self.client.post(
            reverse('api_pipeline_apply', args=[self.project.pk]),
            data=json.dumps({'metadata': {}}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 403)

    def test_apply_returns_409_when_conflicts(self):
        """Server-side guard: returns 409 if can_apply is False (conflict present)."""
        run = make_entity(
            kind='project_run', name='BlockingRun',
            metadata={'name': 'BlockingRun', 'scheduled_start': '2026-01-01', 'scheduled_end': '2026-12-15'},
        )
        EntityRelationship.objects.create(source=self.project, target=run, label='runs')

        # Since Phase 1 has no conflicts, mock the analyzer to test the 409 path
        from unittest.mock import patch
        from pipes.domain.impact import ImpactPlan
        mock_plan = ImpactPlan(entity=self.project, change_summary=[], impacts=[], can_apply=False)
        new_meta = dict(self.project.current_version.metadata)
        new_meta['scheduled_end'] = '2026-11-01'
        with patch('pipes.domain.helpers.entity_update.ImpactAnalyzer') as MockAnalyzer:
            MockAnalyzer.return_value.analyze.return_value = mock_plan
            resp = self.client.post(
                reverse('api_pipeline_apply', args=[self.project.pk]),
                data=json.dumps({'metadata': new_meta}),
                content_type='application/json',
            )
        self.assertEqual(resp.status_code, 409)

    def test_apply_returns_422_on_schema_validation_failure(self):
        """ImpactApplyAPI returns 422 when proposed metadata fails Pydantic schema validation."""
        # Send metadata missing required fields to trigger Pydantic validation error
        invalid_meta = {'name': ''}  # missing all required fields for ProjectSchema
        resp = self.client.post(
            reverse('api_pipeline_apply', args=[self.project.pk]),
            data=json.dumps({'metadata': invalid_meta}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 422)

    def test_apply_returns_422_for_name_longer_than_255(self):
        new_meta = dict(self.project.current_version.metadata, name='x' * 256)
        resp = self.client.post(
            reverse('api_pipeline_apply', args=[self.project.pk]),
            data=json.dumps({'metadata': new_meta}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 422)
        self.assertTrue(resp.json()['errors'])
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, 'Proj')

    def test_apply_returns_422_for_invalid_ifac_project(self):
        """A project in family ifac is validated too, not silently skipped."""
        Family.objects.get_or_create(
            name='ifac',
            defaults={
                'display_name': 'IFAC',
                'validator': 'pipes.family.contrib.ifac.validators.IfacValidator',
            },
        )
        project = Entity.objects.create(family='ifac', kind='project', name='IfacProj')
        EntityVersion.objects.create(
            entity=project, version=1, metadata={'name': 'IfacProj'}, is_current=True,
        )
        bind_editor(self.user, project)
        resp = self.client.post(
            reverse('api_pipeline_apply', args=[project.pk]),
            data=json.dumps({'metadata': {'name': ''}}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 422)
        self.assertTrue(resp.json()['errors'])


def bind_role(user, entity, name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    ct = ContentType.objects.get_for_model(Entity)
    UserResourceBinding.objects.create(
        user=user, content_type=ct, object_id=entity.pk, role=role
    )


def valid_run_metadata(**over):
    meta = {
        'name': 'Run', 'description': 'd', 'assumptions': [], 'requirements': {},
        'scenarios': [], 'scheduled_start': '2026-03-01', 'scheduled_end': '2026-12-01',
        'topology': [],
    }
    meta.update(over)
    return meta


class RunImpactAccessTest(TestCase):
    """A run carries no collaborator bindings; its owning project does."""

    def setUp(self):
        ensure_default_family()
        self.project = make_entity(
            kind='project', name='P',
            metadata={'name': 'P', 'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01'},
        )
        self.run = make_entity(kind='project_run', name='Run', metadata=valid_run_metadata())
        EntityRelationship.objects.create(source=self.project, target=self.run, label='runs')
        self.editor = User.objects.create_user(username='pe', password='pass', email='pe@x.com')
        self.contributor = User.objects.create_user(username='pc', password='pass', email='pc@x.com')
        bind_role(self.editor, self.project, 'Editor', 3)
        bind_role(self.contributor, self.project, 'Contributor', 2)

    def analyze(self):
        return self.client.post(
            reverse('api_pipeline_impact', args=[self.run.pk]),
            data=json.dumps({'proposed_changes': {'description': 'new'}}),
            content_type='application/json',
        )

    def apply(self, metadata):
        return self.client.post(
            reverse('api_pipeline_apply', args=[self.run.pk]),
            data=json.dumps({'metadata': metadata}),
            content_type='application/json',
        )

    def test_project_editor_can_analyze_a_run(self):
        self.client.login(username='pe', password='pass')
        self.assertEqual(self.analyze().status_code, 200)

    def test_project_contributor_cannot_analyze_a_run(self):
        self.client.login(username='pc', password='pass')
        self.assertEqual(self.analyze().status_code, 403)

    def test_project_editor_can_apply_a_run_and_updated_by_is_recorded(self):
        self.client.login(username='pe', password='pass')
        resp = self.apply(valid_run_metadata(description='new'))
        self.assertEqual(resp.status_code, 200)
        version = EntityVersion.objects.get(entity=self.run, is_current=True)
        self.assertEqual(version.metadata['description'], 'new')
        self.assertEqual(version.updated_by, self.editor)

    def test_project_contributor_cannot_apply_a_run(self):
        self.client.login(username='pc', password='pass')
        self.assertEqual(self.apply(valid_run_metadata(description='new')).status_code, 403)
        self.assertEqual(
            EntityVersion.objects.get(entity=self.run).metadata, valid_run_metadata()
        )

    def test_applying_an_invalid_run_gives_422(self):
        self.client.login(username='pe', password='pass')
        resp = self.apply(
            valid_run_metadata(scheduled_start='2026-12-01', scheduled_end='2026-03-01')
        )
        self.assertEqual(resp.status_code, 422)
        self.assertTrue(resp.json()['errors'])
        self.assertEqual(
            EntityVersion.objects.get(entity=self.run).metadata, valid_run_metadata()
        )


class RunNodeEditMatchesFormTest(TestCase):
    """The run node's pipeline panel and the run update form share one edit path."""

    def setUp(self):
        from pipes.domain.helpers.entity_form import build_entity_form_fields
        from pipes.domain.tests.form_helpers import post_from_fields
        from pipes.family.contrib.default.schemas.project_run import ProjectRunSchema

        self.build_fields = build_entity_form_fields
        self.post_from_fields = post_from_fields
        self.schema = ProjectRunSchema
        ensure_default_family()
        self.project = make_entity(
            kind='project', name='P',
            metadata={'name': 'P', 'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01'},
        )
        self.meta = valid_run_metadata(
            assumptions=['a1', 'a2'],
            requirements={'load_growth': 0.02, 'years': [2025, 2030]},
            scenarios=['base', 'high'],
        )
        self.run = make_entity(kind='project_run', name='Run', metadata=self.meta)
        EntityRelationship.objects.create(source=self.project, target=self.run, label='runs')
        self.model = make_entity(
            kind='model', name='M',
            metadata={'name': 'M', 'scheduled_start': '2026-03-01', 'scheduled_end': '2026-11-01'},
        )
        EntityRelationship.objects.create(source=self.run, target=self.model, label='requires')
        # In Progress (the model has a model run): date rules fire only then.
        model_run = make_entity(kind='model_run', name='MR', metadata={'name': 'MR'})
        EntityRelationship.objects.create(source=self.model, target=model_run, label='performs')
        self.editor = User.objects.create_user(username='pe2', password='pass', email='pe2@x.com')
        bind_role(self.editor, self.project, 'Editor', 3)  # bound on the project only
        self.client.login(username='pe2', password='pass')
        self.form_url = reverse('project_run_update', args=[self.project.pk, self.run.pk])

    def api_post(self, name, payload):
        return self.client.post(
            reverse(name, args=[self.run.pk]),
            data=json.dumps(payload),
            content_type='application/json',
        )

    def form_review(self, **overrides):
        from pipes.domain.helpers.entity_update import metadata_fingerprint

        data = self.post_from_fields(self.build_fields(self.meta, self.schema))
        data.update(fingerprint=metadata_fingerprint(self.meta), action='review')
        data.update(overrides)
        return self.client.post(self.form_url, data)

    def test_project_editor_can_analyze_and_apply_a_run(self):
        self.assertEqual(
            self.api_post('api_pipeline_impact', {'proposed_changes': {'description': 'x'}}).status_code,
            200,
        )
        resp = self.api_post('api_pipeline_apply', {'metadata': dict(self.meta, description='x')})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(stored(self.run)['description'], 'x')

    def test_date_shrink_gives_the_same_impact_rows_via_api_and_form(self):
        api = self.api_post('api_pipeline_impact', {'proposed_changes': {'scheduled_end': '2026-06-01'}})
        self.assertEqual(api.status_code, 200)
        form = self.form_review(scheduled_end='2026-06-01')
        self.assertEqual(form.context['mode'], 'review')
        api_rows = api.json()['impacts']
        self.assertEqual([r['entity_id'] for r in api_rows], [self.model.pk])
        self.assertEqual(api_rows, form.context['plan']['impacts'])
        self.assertEqual(api.json()['can_apply'], form.context['can_apply'])

    def test_api_and_form_store_identical_metadata_and_record_updated_by(self):
        review = self.form_review(description='Changed', assumptions='a1\na2\na3')
        proposed = json.loads(review.context['proposed_json'])
        self.assertEqual(proposed['description'], 'Changed')

        # apply through the API on a twin run, through the form on the real one
        twin = make_entity(kind='project_run', name='Run', metadata=dict(self.meta))
        EntityRelationship.objects.create(source=self.project, target=twin, label='runs')
        api = self.client.post(
            reverse('api_pipeline_apply', args=[twin.pk]),
            data=json.dumps({'metadata': proposed}),
            content_type='application/json',
        )
        self.assertEqual(api.status_code, 200)
        from pipes.domain.helpers.entity_update import metadata_fingerprint

        self.client.post(self.form_url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': review.context['proposed_json'],
        })
        self.assertEqual(stored(self.run), stored(twin))
        self.assertEqual(stored(self.run), proposed)
        for entity in (self.run, twin):
            version = EntityVersion.objects.get(entity=entity, is_current=True)
            self.assertEqual(version.updated_by, self.editor)


def stored(entity):
    return EntityVersion.objects.get(entity=entity, is_current=True).metadata


class CompleteLockApiTest(TestCase):
    def setUp(self):
        from django.utils import timezone
        ensure_default_family()
        self.user = User.objects.create_user(username='ed3', password='pass', email='ed3@x.com')
        self.model = make_entity(
            kind='model', name='M',
            metadata={'name': 'M', 'description': 'd', 'scheduled_end': '2026-06-01'},
        )
        self.model.completed_at = timezone.now()
        self.model.save(update_fields=['completed_at'])
        bind_editor(self.user, self.model)
        self.client.login(username='ed3', password='pass')

    def _post(self, name, metadata):
        return self.client.post(
            reverse(name, args=[self.model.pk]),
            data=json.dumps({'metadata': metadata} if name == 'api_pipeline_apply'
                            else {'proposed_changes': metadata}),
            content_type='application/json',
        )

    def test_apply_returns_the_conflict_for_a_locked_field(self):
        meta = {**self.model.current_version.metadata, 'scheduled_end': '2026-09-01'}
        resp = self._post('api_pipeline_apply', meta)
        self.assertEqual(resp.status_code, 409)
        data = resp.json()
        self.assertFalse(data['can_apply'])
        conflicts = [r for r in data['impacts'] if r['impact'] == 'conflict']
        self.assertEqual(conflicts[0]['field'], 'scheduled_end')
        self.assertIn('Reopen it first.', conflicts[0]['message'])
        self.assertEqual(self.model.current_version.metadata['scheduled_end'], '2026-06-01')

    def test_analyze_reports_the_conflict(self):
        resp = self._post('api_pipeline_impact', {'scheduled_end': '2026-09-01'})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data['can_apply'])
        conflicts = [r for r in data['impacts'] if r['impact'] == 'conflict']
        self.assertEqual([r['field'] for r in conflicts], ['scheduled_end'])
        self.assertIn('Reopen it first.', conflicts[0]['message'])

    def test_apply_allows_an_editable_field(self):
        from django.utils import timezone
        project = make_entity(
            kind='project', name='Proj',
            metadata={
                'name': 'Proj', 'title': '', 'description': '',
                'owner': {'first_name': 'Alice', 'last_name': 'Smith', 'email': 'alice@x.com', 'organization': 'NLR'},
                'assumptions': [], 'requirements': [], 'scenarios': [],
                'sensitivities': [], 'milestones': [],
                'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01',
            },
        )
        project.completed_at = timezone.now()
        project.save(update_fields=['completed_at'])
        bind_editor(self.user, project)
        meta = {**project.current_version.metadata, 'description': 'new'}
        resp = self.client.post(
            reverse('api_pipeline_apply', args=[project.pk]),
            data=json.dumps({'metadata': meta}), content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(project.current_version.metadata['description'], 'new')

    def test_apply_omitting_a_stored_key_on_a_complete_model_is_a_conflict(self):
        before = dict(self.model.current_version.metadata)
        omitted = {k: v for k, v in before.items() if k != 'scheduled_end'}
        resp = self._post('api_pipeline_apply', omitted)
        self.assertEqual(resp.status_code, 409)
        data = resp.json()
        self.assertFalse(data['can_apply'])
        conflicts = [r for r in data['impacts'] if r['impact'] == 'conflict']
        self.assertEqual([r['field'] for r in conflicts], ['scheduled_end'])
        self.assertEqual(stored(self.model), before)

    def test_apply_omitting_an_editable_key_on_a_complete_model_is_allowed(self):
        omitted = {k: v for k, v in self.model.current_version.metadata.items() if k != 'description'}
        resp = self._post('api_pipeline_apply', omitted)
        self.assertNotEqual(resp.status_code, 409)

    def test_apply_omitting_a_stored_key_on_a_success_task_is_a_conflict(self):
        task = make_entity(
            kind='task', name='T',
            metadata={'name': 'T', 'status': 'SUCCESS', 'notes': 'n', 'input_datasets': ['A']},
        )
        bind_editor(self.user, task)
        before = dict(task.current_version.metadata)
        omitted = {k: v for k, v in before.items() if k != 'input_datasets'}
        resp = self.client.post(
            reverse('api_pipeline_apply', args=[task.pk]),
            data=json.dumps({'metadata': omitted}), content_type='application/json',
        )
        self.assertEqual(resp.status_code, 409)
        conflicts = [r for r in resp.json()['impacts'] if r['impact'] == 'conflict']
        self.assertEqual([r['field'] for r in conflicts], ['input_datasets'])
        self.assertEqual(stored(task), before)
