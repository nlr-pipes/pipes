from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from django.contrib.contenttypes.models import ContentType


def make_entity(family, kind, name, user, metadata=None):
    e = Entity.objects.create(family=family, kind=kind, name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata=metadata or {'name': name},
    )
    return e


class ProjectDatasetViewsTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u1', password='pass')
        self.client.force_login(self.user)
        role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        self.project = make_entity('default', 'project', 'proj1', self.user,
            metadata={'name': 'proj1', 'title': 'P', 'scheduled_start': '2025-01-01',
                      'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}})
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(user=self.user, content_type=ct,
            object_id=self.project.pk, role=role)

        self.project_run = make_entity('default', 'project_run', 'run1', self.user,
            metadata={'name': 'run1', 'description': 'r',
                      'scheduled_start': '2025-03-01', 'scheduled_end': '2025-09-30'})
        self.model = make_entity('default', 'model', 'dsgrid', self.user,
            metadata={'name': 'dsgrid', 'type': 'Demand', 'description': 'd',
                      'modeling_team': 't', 'scheduled_start': '2025-03-01',
                      'scheduled_end': '2025-04-30'})
        self.model_run = make_entity('default', 'model_run', 'mr1', self.user,
            metadata={'name': 'mr1', 'description': 'run1', 'version': '1.0'})
        self.dataset = make_entity('default', 'dataset', 'ds1', self.user,
            metadata={'name': 'ds1', 'description': 'dataset1', 'version': '1.0',
                      'scenarios': [], 'registration_author': {'email': 'a@b.com'},
                      'source_code': {'location': ''}})

        EntityRelationship.objects.create(source=self.project, target=self.project_run,
            label='runs', created_by=self.user)
        EntityRelationship.objects.create(source=self.project_run, target=self.model,
            label='requires', created_by=self.user)
        EntityRelationship.objects.create(source=self.model, target=self.model_run,
            label='performs', created_by=self.user)
        EntityRelationship.objects.create(source=self.model_run, target=self.dataset,
            label='produced', created_by=self.user)

    def test_list_get_200(self):
        url = reverse('project_dataset_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_detail_get_200(self):
        url = reverse('project_dataset_detail', kwargs={
            'project_pk': self.project.pk,
            'run_pk': self.project_run.pk,
            'model_pk': self.model.pk,
            'model_run_pk': self.model_run.pk,
            'ds_pk': self.dataset.pk,
        })
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_delete_removes_entity(self):
        url = reverse('project_dataset_delete', kwargs={
            'project_pk': self.project.pk,
            'run_pk': self.project_run.pk,
            'model_pk': self.model.pk,
            'model_run_pk': self.model_run.pk,
            'ds_pk': self.dataset.pk,
        })
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Entity.objects.filter(pk=self.dataset.pk).exists())

    def test_unauthenticated_redirects(self):
        self.client.logout()
        url = reverse('project_dataset_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 302)


RICH_DATASET_META = {
    'name': 'ds-rich',
    'display_name': 'Rich Dataset Display',
    'description': 'A rich dataset. ' + 'Long description text. ' * 100,
    'version': 'v4.2',
    'hash_value': 'sha256:abc123def',
    'previous_version': 'v4.1-prev',
    'data_format': 'parquet,csv',
    'schema_info': 'Columns: ts, load_mw',
    'location': {'bucket': 'nlr-data', 'prefix': {'path': 'a/b', 'parts': [1, 2]}},
    'registration_author': {
        'email': 'jane@example.org', 'first_name': 'Jane', 'last_name': 'Doe', 'organization': 'Acme Labs',
    },
    'weather_years': [2012, 2013],
    'model_years': [2030, 2040],
    'units': ['MW', 'GWh'],
    'temporal_info': {'extent': 'full-year-2030', 'fidelity': 'hourly', 'other': {'tz': 'UTC'}},
    'spatial_info': {'extent': 'CONUS-extent', 'fidelity': 'county', 'other': {'crs': 'EPSG:4326'}},
    'scenarios': ['baseline-scn', 'high-electrification'],
    'sensitivities': ['sens-low', 'sens-high'],
    'source_code': {
        'location': 'https://example.org/ds-repo.git',
        'branch': 'feature-ds',
        'tag': 'v4.2-tag',
        'image': 'registry.example.org/ds:4',
    },
    'relevant_links': ['https://example.org/link-one', 'https://example.org/link-two'],
    'comments': 'Registration comments here',
    'resource_url': 'https://example.org/resource/ds-rich',
    'other': {'note': 'extra-note', 'nested': {'deep': 'deep-value'}},
}


def _role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class DatasetDetailBase(TestCase):
    def build(self, metadata=None):
        self.project = make_entity('default', 'project', 'proj1', None)
        self.project_run = make_entity('default', 'project_run', 'run1', None)
        self.model = make_entity('default', 'model', 'dsgrid', None)
        self.model_run = make_entity('default', 'model_run', 'mr1', None)
        self.dataset = Entity.objects.create(family='default', kind='dataset', name='ds-rich')
        self.version = EntityVersion.objects.create(
            entity=self.dataset, version=1, is_current=True,
            metadata=dict(metadata if metadata is not None else RICH_DATASET_META),
        )
        EntityRelationship.objects.create(source=self.project, target=self.project_run, label='runs')
        EntityRelationship.objects.create(source=self.project_run, target=self.model, label='requires')
        EntityRelationship.objects.create(source=self.model, target=self.model_run, label='performs')
        EntityRelationship.objects.create(source=self.model_run, target=self.dataset, label='produced')
        self.url = reverse('project_dataset_detail', args=[
            self.project.pk, self.project_run.pk, self.model.pk, self.model_run.pk, self.dataset.pk,
        ])
        self.edit_url = reverse('project_dataset_update', args=[self.project.pk, self.dataset.pk])
        self.delete_url = reverse('project_dataset_delete', args=[
            self.project.pk, self.project_run.pk, self.model.pk, self.model_run.pk, self.dataset.pk,
        ])
        ct = ContentType.objects.get_for_model(Entity)
        self.users = {}
        for username, role_name, level in (
            ('viewer', 'Viewer', 1), ('contrib', 'Contributor', 2), ('editor', 'Editor', 3), ('admin', 'Admin', 5),
        ):
            user = User.objects.create_user(username=username, password='pass')
            UserResourceBinding.objects.create(
                user=user, content_type=ct, object_id=self.project.pk, role=_role(role_name, level)
            )
            self.users[username] = user

    def get(self, username):
        self.client.force_login(self.users[username])
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response


class ProjectDatasetDetailRichDisplayTest(DatasetDetailBase):
    """The page shows every DatasetSchema field through the shared display component."""

    def setUp(self):
        self.build()

    def html(self):
        return self.get('viewer').content.decode()

    def test_every_dataset_schema_field_is_visible(self):
        html = self.html()
        for text in (
            'ds-rich', 'Rich Dataset Display', 'v4.2', 'sha256:abc123def', 'v4.1-prev', 'parquet,csv',
            'Columns: ts, load_mw', 'Registration comments here', 'https://example.org/resource/ds-rich',
            'nlr-data', 'prefix', 'a/b', '1, 2',                                   # location dict, nested
            'jane@example.org', 'Jane', 'Doe', 'Acme Labs',                        # registration_author
            '>2012</li>', '>2013</li>', '>2030</li>', '>2040</li>',                # int lists, one item each
            'MW', 'GWh',
            'full-year-2030', 'hourly', 'tz', 'UTC',                               # temporal_info (+ other)
            'CONUS-extent', 'county', 'crs', 'EPSG:4326',                          # spatial_info (+ other)
            'baseline-scn', 'high-electrification', 'sens-low', 'sens-high',
            'https://example.org/ds-repo.git', 'feature-ds', 'v4.2-tag',           # source_code group
            'registry.example.org/ds:4',
            'https://example.org/link-one', 'https://example.org/link-two',         # relevant_links
            'extra-note', 'nested', 'deep', 'deep-value',                          # other dict, nested
        ):
            self.assertIn(text, html, text)

    def test_source_code_shows_the_real_schema_fields(self):
        html = self.html()
        for label in ('Location', 'Branch', 'Tag', 'Image'):
            self.assertIn(f'>{label}</td>', html, label)

    def test_odd_stored_shapes_still_render_with_readable_labels(self):
        self.version.metadata = dict(
            RICH_DATASET_META,
            registration_author='not a group',
            temporal_info=['not', 'a', 'group'],
            units={'not': 'a list'},
            location='not a dict',
            other=5,
            weather_years='2007',
        )
        self.version.save()
        html = self.html()
        self.assertIn('class="entity-view"', html)
        self.assertIn('not a group', html)
        for label in ('Registration author', 'Temporal info', 'Weather years', 'Previous version'):
            self.assertIn(label, html, label)
        self.assertNotIn('name of previous version of dataset path', html)

    def test_sections_use_the_shared_component_and_no_field_is_repeated(self):
        response = self.get('viewer')
        keys = [s['key'] for s in response.context['entity_view']['sections']]
        for key in (
            'registration_author', 'temporal_info', 'spatial_info', 'source_code', 'weather_years', 'model_years',
            'units', 'scenarios', 'sensitivities', 'relevant_links', 'location', 'other',
        ):
            self.assertIn(key, keys)
        html = response.content.decode()
        self.assertIn('class="entity-view"', html)
        self.assertEqual(html.count(RICH_DATASET_META['description']), 1)
        self.assertEqual(html.count('sha256:abc123def'), 1)
        self.assertEqual(html.count('Registration comments here'), 1)
        self.assertEqual(html.count('feature-ds'), 1)
        self.assertEqual(html.count('jane@example.org'), 1)
        self.assertEqual(html.count('baseline-scn'), 1)
        self.assertEqual(html.count('deep-value'), 1)

    def test_long_description_is_not_truncated(self):
        self.assertIn(RICH_DATASET_META['description'], self.html())

    def test_user_text_is_escaped(self):
        meta = dict(RICH_DATASET_META)
        meta['name'] = '<script>alert(1)</script>'
        meta['display_name'] = '<script>alert(7)</script>'
        meta['registration_author'] = dict(meta['registration_author'], first_name='<script>alert(2)</script>')
        meta['scenarios'] = ['<script>alert(3)</script>']
        meta['relevant_links'] = ['<script>alert(8)</script>']
        meta['source_code'] = {'location': '<script>alert(6)</script>'}
        meta['location'] = {'<b>k</b>': '<img src=x onerror=alert(4)>'}
        meta['other'] = {'k': {'<i>n</i>': '<script>alert(5)</script>'}}
        self.version.metadata = meta
        self.version.save()
        html = self.html()
        self.assertNotIn('<script>alert', html)
        self.assertNotIn('<img src=x', html)
        self.assertNotIn('<b>k</b>', html)
        self.assertNotIn('<i>n</i>', html)
        self.assertIn('&lt;script&gt;alert(3)&lt;/script&gt;', html)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html)

    def test_existing_content_is_still_present(self):
        task = make_entity('default', 'task', 'task-a', None, metadata={
            'name': 'task-a', 'label': 'QAQC', 'status': 'SUCCESS',
        })
        EntityRelationship.objects.create(source=self.dataset, target=task, label='used')
        response = self.get('viewer')
        html = response.content.decode()
        self.assertIn(reverse('project_task_detail', args=[self.project.pk, task.pk]), html)
        for text in ('task-a', 'QAQC', 'SUCCESS', 'Context'):
            self.assertIn(text, html, text)
        self.assertEqual([t['name'] for t in response.context['tasks']], ['task-a'])
        self.assertIn(reverse('project_run_detail', args=[self.project.pk, self.project_run.pk]), html)
        self.assertIn(reverse('project_model_detail', args=[self.project.pk, self.model.pk]), html)
        self.assertIn(
            reverse('project_model_run_detail', args=[self.project.pk, self.model.pk, self.model_run.pk]), html
        )
        self.assertIn(reverse('project_dataset_list', args=[self.project.pk]), html)
        self.assertIn(reverse('project_overview', args=[self.project.pk]), html)
        self.assertIn('breadcrumb', html)
        self.assertIn('Rich Dataset Display', html)

    def test_dataset_without_tasks_or_metadata_renders(self):
        self.version.metadata = {}
        self.version.save()
        response = self.get('viewer')
        self.assertContains(response, 'tasks yet')

    def test_superuser_sees_everything(self):
        admin = User.objects.create_superuser(username='root', password='pass')
        self.client.force_login(admin)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['is_editor'])
        self.assertContains(response, f'href="{self.edit_url}"')
        self.assertContains(response, self.delete_url)
        self.assertContains(response, 'deleteDatasetModal')


class ProjectDatasetDetailActionsTest(DatasetDetailBase):
    """Edit for Editors and above; Delete (in a centered modal) for Admins only; From Config for Contributors."""

    def setUp(self):
        self.build()

    def test_edit_hidden_from_viewer_and_contributor(self):
        for username in ('viewer', 'contrib'):
            response = self.get(username)
            self.assertNotContains(response, self.edit_url)
            self.assertNotContains(response, 'fa-gear')
            self.assertNotContains(response, 'Edit Dataset')
            self.assertFalse(response.context['is_editor'], username)

    def test_edit_visible_to_editor_and_admin(self):
        for username in ('editor', 'admin'):
            response = self.get(username)
            self.assertContains(response, f'href="{self.edit_url}"')
            self.assertContains(response, 'Edit Dataset')
            self.assertTrue(response.context['is_editor'], username)

    def test_delete_only_for_admin(self):
        for username in ('viewer', 'contrib', 'editor'):
            response = self.get(username)
            self.assertNotContains(response, self.delete_url)
            self.assertNotContains(response, 'deleteDatasetModal')
            self.assertNotContains(response, 'Danger Zone')
        response = self.get('admin')
        self.assertContains(response, self.delete_url)
        self.assertContains(response, 'Danger Zone')
        self.assertContains(response, 'modal-dialog modal-dialog-centered')
        self.assertContains(response, 'id="deleteDatasetModal"')

    def test_add_task_menu_is_for_contributors_and_above(self):
        config_link = f'anchor={self.dataset.pk}&kind=task'
        self.assertNotContains(self.get('viewer'), 'kind=task')
        for username in ('contrib', 'editor', 'admin'):
            self.assertContains(self.get(username), config_link)
