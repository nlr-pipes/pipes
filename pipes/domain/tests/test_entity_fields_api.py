import json

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from django.utils import timezone

from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.models import Family

User = get_user_model()


def make_entity(kind='project', name='E', metadata=None, with_version=True):
    entity = Entity.objects.create(family='default', kind=kind, name=name)
    if with_version:
        EntityVersion.objects.create(
            entity=entity, version=1, metadata=metadata or {'name': name}, is_current=True
        )
    return entity


def bind_role(user, entity, name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    UserResourceBinding.objects.create(
        user=user,
        content_type=ContentType.objects.get_for_model(Entity),
        object_id=entity.pk,
        role=role,
    )


def run_metadata(**over):
    meta = {
        'name': 'Run', 'description': 'd', 'assumptions': [], 'requirements': {},
        'scenarios': [], 'scheduled_start': '2026-03-01', 'scheduled_end': '2026-12-01',
        'topology': [],
    }
    meta.update(over)
    return meta


class EntityFieldsFixtureMixin:
    """A project with one run, and a viewer, an editor and an outsider (only the first two bound)."""

    def setUp(self):
        Family.objects.get_or_create(
            name='default',
            defaults={
                'display_name': 'Default',
                'validator': 'pipes.family.contrib.default.validators.DefaultValidator',
            },
        )
        self.project = make_entity(
            'project', 'P',
            {'name': 'P', 'scheduled_start': '2026-01-01', 'scheduled_end': '2027-01-01'},
        )
        self.run = make_entity('project_run', 'Run', run_metadata())
        EntityRelationship.objects.create(source=self.project, target=self.run, label='runs')
        self.viewer = User.objects.create_user(username='v', password='pass', email='v@x.com')
        self.editor = User.objects.create_user(username='e', password='pass', email='e@x.com')
        self.outsider = User.objects.create_user(username='o', password='pass', email='o@x.com')
        bind_role(self.viewer, self.project, 'Viewer', 1)
        bind_role(self.editor, self.project, 'Editor', 3)


class EntityFieldsAPITest(EntityFieldsFixtureMixin, TestCase):
    FIELD_KEYS = {
        'name', 'label', 'widget', 'value', 'display', 'required', 'help', 'children', 'rows', 'choices',
    }

    def url(self, pk):
        return reverse('api_entity_fields', args=[pk])

    def test_viewer_reads_a_project(self):
        self.client.login(username='v', password='pass')
        resp = self.client.get(self.url(self.project.pk))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(
            set(data), {'entity_id', 'kind', 'kind_label', 'name', 'can_edit', 'stage', 'stage_label', 'fields'}
        )
        self.assertEqual(data['entity_id'], self.project.pk)
        self.assertEqual(data['kind'], 'project')
        self.assertEqual(data['name'], 'P')
        self.assertFalse(data['can_edit'])
        self.assertTrue(data['fields'])
        for field in data['fields']:
            self.assertEqual(set(field), self.FIELD_KEYS)

    def test_viewer_reads_a_run_through_the_project_binding(self):
        self.client.login(username='v', password='pass')
        resp = self.client.get(self.url(self.run.pk))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['kind'], 'project_run')
        self.assertFalse(data['can_edit'])
        names = [f['name'] for f in data['fields']]
        self.assertIn('topology', names)

    def test_editor_can_edit(self):
        self.client.login(username='e', password='pass')
        self.assertTrue(self.client.get(self.url(self.run.pk)).json()['can_edit'])

    def make_team(self, family='default', name='Alpha'):
        team = make_entity(
            'team', name,
            {
                'name': name, 'description': 'd',
                'members': [
                    {'email': 'ann@x.com', 'first_name': 'Ann', 'last_name': 'Lee', 'organization': 'Org'},
                ],
            },
        )
        team.family = family
        team.save()
        EntityRelationship.objects.create(source=self.project, target=team, label='_contains')
        return team

    def test_viewer_reads_a_team_through_the_project_binding(self):
        team = self.make_team()
        self.client.login(username='v', password='pass')
        resp = self.client.get(self.url(team.pk))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['kind'], 'team')
        self.assertFalse(data['can_edit'])
        by_name = {f['name']: f for f in data['fields']}
        self.assertIn('name', by_name)
        self.assertIn('description', by_name)
        members = by_name['members']
        self.assertEqual(members['widget'], 'rows')
        self.assertEqual(len(members['rows']), 1)
        row_names = {c['name'] for c in members['rows'][0]}
        self.assertTrue({'email', 'first_name', 'last_name', 'organization'} <= row_names)

    def test_editor_can_edit_a_team(self):
        team = self.make_team()
        self.client.login(username='e', password='pass')
        self.assertTrue(self.client.get(self.url(team.pk)).json()['can_edit'])

    def test_team_of_an_ifac_project_is_served(self):
        Family.objects.get_or_create(
            name='ifac',
            defaults={
                'display_name': 'IFAC',
                'validator': 'pipes.family.contrib.ifac.validators.IfacValidator',
            },
        )
        team = self.make_team(family='ifac', name='IT')
        self.client.login(username='v', password='pass')
        resp = self.client.get(self.url(team.pk))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['kind'], 'team')

    def make_model(self, family='default', name='Reeds'):
        model = make_entity(
            'model', name,
            {
                'name': name, 'type': 'Capacity Expansion', 'description': 'd',
                'modeling_team': 'Alpha', 'assumptions': ['a1'], 'requirements': {'cpu': '4'},
                'scheduled_start': '2026-03-01', 'scheduled_end': '2026-10-01',
                'expected_scenarios': ['s1'],
                'scenario_mappings': [
                    {'model_scenario': 'ms', 'project_scenarios': ['ps1', 'ps2'], 'description': 'x', 'other': {}},
                ],
                'other': {},
            },
        )
        model.family = family
        model.save()
        EntityRelationship.objects.create(source=self.run, target=model, label='requires')
        return model

    def test_viewer_reads_a_model_through_the_project_binding(self):
        model = self.make_model()
        self.client.login(username='v', password='pass')
        resp = self.client.get(self.url(model.pk))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['kind'], 'model')
        self.assertFalse(data['can_edit'])
        by_name = {f['name']: f for f in data['fields']}
        self.assertEqual(by_name['scenario_mappings']['widget'], 'rows')
        self.assertEqual(len(by_name['scenario_mappings']['rows']), 1)
        self.assertEqual(by_name['assumptions']['widget'], 'list')
        self.assertEqual(by_name['requirements']['widget'], 'dict')
        for field in data['fields']:
            self.assertEqual(set(field), self.FIELD_KEYS)

    def test_editor_can_edit_a_model(self):
        model = self.make_model()
        self.client.login(username='e', password='pass')
        self.assertTrue(self.client.get(self.url(model.pk)).json()['can_edit'])

    def test_model_of_an_ifac_project_is_served_as_a_tool(self):
        call_command('sync_families', verbosity=0)
        model = self.make_model(family='ifac')
        self.client.login(username='v', password='pass')
        resp = self.client.get(self.url(model.pk))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['kind'], 'model')
        self.assertEqual(data['kind_label'], 'Tool')

    def make_model_run(self, family='default', name='MR1'):
        model = self.make_model(family=family, name='Parent')
        model_run = make_entity(
            'model_run', name,
            {
                'name': name, 'description': 'd', 'version': 'v1', 'assumptions': ['a1'],
                'notes': 'n',
                'source_code': {'location': 'loc', 'branch': 'main', 'tag': 't', 'image': 'img'},
                'config': {'threads': 4}, 'env_deps': {'python': '3.12'},
            },
        )
        model_run.family = family
        model_run.save()
        EntityRelationship.objects.create(source=model, target=model_run, label='performs')
        return model_run

    def test_viewer_reads_a_model_run_through_the_project_binding(self):
        model_run = self.make_model_run()
        self.client.login(username='v', password='pass')
        resp = self.client.get(self.url(model_run.pk))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['kind'], 'model_run')
        self.assertFalse(data['can_edit'])
        by_name = {f['name']: f for f in data['fields']}
        self.assertEqual(by_name['assumptions']['widget'], 'list')
        self.assertEqual(by_name['source_code']['widget'], 'group')
        self.assertEqual(by_name['config']['widget'], 'dict')
        self.assertEqual(by_name['env_deps']['widget'], 'dict')
        for field in data['fields']:
            self.assertEqual(set(field), self.FIELD_KEYS)

    def test_editor_can_edit_a_model_run(self):
        model_run = self.make_model_run()
        self.client.login(username='e', password='pass')
        self.assertTrue(self.client.get(self.url(model_run.pk)).json()['can_edit'])

    def test_model_run_of_an_ifac_project_is_served_as_a_tool_run(self):
        call_command('sync_families', verbosity=0)
        model_run = self.make_model_run(family='ifac')
        self.client.login(username='v', password='pass')
        resp = self.client.get(self.url(model_run.pk))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['kind_label'], 'Tool Run')

    def make_dataset(self, family='default', name='DS1'):
        model_run = self.make_model_run(family=family, name='ParentRun')
        dataset = make_entity(
            'dataset', name,
            {
                'name': name, 'version': 'v1', 'description': 'd', 'location': {'path': 'x'},
                'registration_author': {
                    'email': 'a@x.org', 'first_name': 'A', 'last_name': 'B', 'organization': 'O',
                },
                'model_years': [2030, 2040], 'units': ['MW'], 'scenarios': ['base'],
                'temporal_info': {'extent': '2030', 'fidelity': 'hourly', 'other': {}},
                'spatial_info': {'extent': 'US', 'fidelity': 'state', 'other': {}},
                'source_code': {'location': 'loc', 'branch': 'main', 'tag': 't', 'image': 'img'},
                'other': {'k': 'v'},
            },
        )
        dataset.family = family
        dataset.save()
        EntityRelationship.objects.create(source=model_run, target=dataset, label='produced')
        return dataset

    def test_viewer_reads_a_dataset_through_the_project_binding(self):
        dataset = self.make_dataset()
        self.client.login(username='v', password='pass')
        resp = self.client.get(self.url(dataset.pk))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['kind'], 'dataset')
        self.assertFalse(data['can_edit'])
        by_name = {f['name']: f for f in data['fields']}
        for group in ('registration_author', 'temporal_info', 'spatial_info', 'source_code'):
            self.assertEqual(by_name[group]['widget'], 'group', group)
        for name in ('model_years', 'units', 'scenarios', 'weather_years', 'relevant_links'):
            self.assertEqual(by_name[name]['widget'], 'list', name)
        self.assertEqual(by_name['location']['widget'], 'dict')
        self.assertEqual(by_name['other']['widget'], 'dict')
        for field in data['fields']:
            self.assertEqual(set(field), self.FIELD_KEYS)

    def test_editor_can_edit_a_dataset(self):
        dataset = self.make_dataset()
        self.client.login(username='e', password='pass')
        self.assertTrue(self.client.get(self.url(dataset.pk)).json()['can_edit'])

    def test_non_collaborator_gets_403(self):
        self.client.login(username='o', password='pass')
        self.assertEqual(self.client.get(self.url(self.project.pk)).status_code, 403)

    def test_superuser_passes(self):
        User.objects.create_superuser(username='su', password='pass', email='su@x.com')
        self.client.login(username='su', password='pass')
        resp = self.client.get(self.url(self.project.pk))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()['can_edit'])

    def test_anonymous_is_refused(self):
        resp = self.client.get(self.url(self.project.pk))
        self.assertIn(resp.status_code, (401, 403))

    def test_unsupported_kind_is_404(self):
        unsupported = make_entity('catalog_model', 'C', {'name': 'C'})
        bind_role(self.viewer, unsupported, 'Viewer', 1)
        self.client.login(username='v', password='pass')
        self.assertEqual(self.client.get(self.url(unsupported.pk)).status_code, 404)

    def test_entity_without_current_version_is_404(self):
        bare = make_entity('project', 'Bare', with_version=False)
        bind_role(self.viewer, bare, 'Viewer', 1)
        self.client.login(username='v', password='pass')
        self.assertEqual(self.client.get(self.url(bare.pk)).status_code, 404)

    def test_unknown_pk_is_404(self):
        self.client.login(username='v', password='pass')
        self.assertEqual(self.client.get(self.url(999999)).status_code, 404)

    def test_underscore_keys_are_not_fields_and_markup_stays_a_json_string(self):
        payload = '<script>alert(1)</script>'
        meta = run_metadata(description=payload, _entity_pk=5, _kind_label='x')
        run = make_entity('project_run', 'Run2', meta)
        EntityRelationship.objects.create(source=self.project, target=run, label='runs')
        self.client.login(username='v', password='pass')
        resp = self.client.get(self.url(run.pk))
        self.assertEqual(resp.status_code, 200)
        data = json.loads(resp.content.decode())
        self.assertEqual(data, resp.json())
        names = [f['name'] for f in data['fields']]
        self.assertFalse([n for n in names if n.startswith('_')])
        description = next(f for f in data['fields'] if f['name'] == 'description')
        self.assertEqual(description['value'], payload)
        self.assertEqual(description['display'], payload)
        self.assertEqual(resp['Content-Type'], 'application/json')


class EntityFieldsAPIStageTest(EntityFieldsFixtureMixin, TestCase):
    """`stage` and `stage_label` come from the same function as the detail pages (ADR 0037 §5)."""

    def url(self, pk):
        return reverse('api_entity_fields', args=[pk])

    def stage_of(self, entity):
        self.client.login(username='v', password='pass')
        data = self.client.get(self.url(entity.pk)).json()
        return data['stage'], data['stage_label']

    def mark(self, entity):
        entity.completed_at = timezone.now()
        entity.save(update_fields=['completed_at'])

    def test_planning(self):
        self.assertEqual(self.stage_of(self.run), ('planning', 'Planning'))

    def test_in_progress(self):
        model = make_entity('model', 'M', {'name': 'M'})
        EntityRelationship.objects.create(source=self.run, target=model, label='requires')
        model_run = make_entity('model_run', 'MR', {'name': 'MR'})
        EntityRelationship.objects.create(source=model, target=model_run, label='performs')
        self.assertEqual(self.stage_of(model), ('in_progress', 'In Progress'))
        self.assertEqual(self.stage_of(self.run), ('in_progress', 'In Progress'))
        self.assertEqual(self.stage_of(self.project), ('in_progress', 'In Progress'))

    def test_complete(self):
        self.mark(self.run)
        self.assertEqual(self.stage_of(self.run), ('complete', 'Complete'))

    def test_task_follows_status(self):
        task = make_entity('task', 'T', {'name': 'T', 'status': 'RUNNING'})
        EntityRelationship.objects.create(source=self.project, target=task, label='used')
        self.assertEqual(self.stage_of(task), ('in_progress', 'In Progress'))
        done = make_entity('task', 'T2', {'name': 'T2', 'status': 'SUCCESS'})
        EntityRelationship.objects.create(source=self.project, target=done, label='used')
        self.assertEqual(self.stage_of(done), ('complete', 'Complete'))

    def test_team_has_no_stage(self):
        team = make_entity('team', 'Alpha', {'name': 'Alpha', 'description': '', 'members': []})
        EntityRelationship.objects.create(source=self.project, target=team, label='_contains')
        self.assertEqual(self.stage_of(team), (None, None))
