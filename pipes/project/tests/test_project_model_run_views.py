from django.contrib.auth.models import User
from django.core.management import call_command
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


class ProjectModelRunListViewTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u1', password='pass')
        self.client.force_login(self.user)
        role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        self.project = make_entity('default', 'project', 'proj1', self.user,
            metadata={'name': 'proj1', 'title': 'P', 'scheduled_start': '2025-01-01',
                      'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}})
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(user=self.user, content_type=ct,
            object_id=self.project.pk, role=role)
        self.run_entity = make_entity('default', 'project_run', 'run1', self.user,
            metadata={'name': 'run1', 'description': 'r', 'scheduled_start': '2025-03-01',
                      'scheduled_end': '2025-09-30'})
        self.model = make_entity('default', 'model', 'dsgrid', self.user,
            metadata={'name': 'dsgrid', 'type': 'Demand', 'description': 'd',
                      'modeling_team': 't', 'scheduled_start': '2025-03-01',
                      'scheduled_end': '2025-04-30'})
        EntityRelationship.objects.create(source=self.project, target=self.run_entity,
            label='runs', created_by=self.user)
        EntityRelationship.objects.create(source=self.run_entity, target=self.model,
            label='requires', created_by=self.user)
        self.model_run = make_entity('default', 'model_run', 'mr1', self.user,
            metadata={'name': 'mr1', 'description': 'run1', 'version': '1.0'})
        EntityRelationship.objects.create(source=self.model, target=self.model_run,
            label='performs', created_by=self.user)
        self.url = reverse('project_model_detail',
            kwargs={'project_pk': self.project.pk, 'model_pk': self.model.pk})

    def test_get_200(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_unauthenticated_redirects(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_detail_get_200(self):
        url = reverse('project_model_run_detail',
            kwargs={'project_pk': self.project.pk, 'model_pk': self.model.pk,
                    'run_pk': self.model_run.pk})
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_delete_removes_entity(self):
        url = reverse('project_model_run_delete',
            kwargs={'project_pk': self.project.pk, 'model_pk': self.model.pk,
                    'run_pk': self.model_run.pk})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Entity.objects.filter(pk=self.model_run.pk).exists())


RICH_RUN_META = {
    'name': 'Run Alpha',
    'description': 'A rich run. ' + 'Long description text. ' * 100,
    'version': 'v2.3.1',
    'assumptions': ['Gas price flat', 'No new tariffs'],
    'notes': 'Remember the seed value',
    'source_code': {
        'location': 'https://example.org/repo.git',
        'branch': 'feature-x',
        'tag': 'v2.3.1',
        'image': 'registry.example.org/run:2',
    },
    'config': {'solver': 'highs', 'tolerances': {'abs': 1e-06, 'rel': 0.001}, 'years': [2025, 2030]},
    'env_deps': {'python': '3.11', 'packages': ['numpy', 'pandas']},
}


def _role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectModelRunDetailRichDisplayTest(TestCase):
    """The page shows every ModelRunSchema field through the shared display component."""

    def setUp(self):
        self.user = User.objects.create_user(username='viewer', password='pass')
        self.project = make_entity('default', 'project', 'proj1', self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=_role('Viewer', 1)
        )
        self.project_run = make_entity('default', 'project_run', 'run1', self.user)
        self.model = make_entity('default', 'model', 'dsgrid', self.user)
        EntityRelationship.objects.create(source=self.project, target=self.project_run, label='runs')
        EntityRelationship.objects.create(source=self.project_run, target=self.model, label='requires')
        self.model_run = Entity.objects.create(family='default', kind='model_run', name='Run Alpha')
        self.version = EntityVersion.objects.create(
            entity=self.model_run, version=1, is_current=True, metadata=dict(RICH_RUN_META)
        )
        EntityRelationship.objects.create(source=self.model, target=self.model_run, label='performs')
        self.url = reverse('project_model_run_detail', args=[self.project.pk, self.model.pk, self.model_run.pk])
        self.client.force_login(self.user)

    def html(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_every_model_run_schema_field_is_visible(self):
        html = self.html()
        for text in (
            'Run Alpha', 'v2.3.1', 'Remember the seed value',
            'Gas price flat', 'No new tariffs',                          # assumptions list
            'https://example.org/repo.git', 'feature-x',                  # source_code group
            'registry.example.org/run:2',
            'solver', 'highs', 'tolerances', 'abs: 1e-06', 'rel: 0.001', # config dict incl. nested
            '2025, 2030',
            'python', '3.11', 'packages', 'numpy, pandas',                # env_deps dict
        ):
            self.assertIn(text, html, text)

    def test_source_code_shows_the_real_schema_fields(self):
        html = self.html()
        for label in ('Location', 'Branch', 'Tag', 'Image'):
            self.assertIn(f'>{label}</td>', html, label)

    def test_odd_stored_shapes_still_render(self):
        self.version.metadata = dict(
            RICH_RUN_META, assumptions='not a list', source_code=['not', 'a', 'group'], config='plain', env_deps=7,
        )
        self.version.save()
        html = self.html()
        self.assertIn('class="entity-view"', html)
        self.assertIn('not a list', html)
        self.assertIn('Source code', html)

    def test_sections_use_the_shared_component_and_no_field_is_repeated(self):
        response = self.client.get(self.url)
        keys = [s['key'] for s in response.context['entity_view']['sections']]
        for key in ('assumptions', 'source_code', 'config', 'env_deps'):
            self.assertIn(key, keys)
        html = response.content.decode()
        self.assertIn('class="entity-view"', html)
        self.assertEqual(html.count('Gas price flat'), 1)
        self.assertEqual(html.count('Remember the seed value'), 1)
        self.assertEqual(html.count(RICH_RUN_META['description']), 1)
        self.assertEqual(html.count('feature-x'), 1)
        self.assertEqual(html.count('highs'), 1)

    def test_long_description_is_not_truncated(self):
        self.assertIn(RICH_RUN_META['description'], self.html())

    def test_user_text_is_escaped(self):
        meta = dict(RICH_RUN_META)
        meta['name'] = '<script>alert(1)</script>'
        meta['assumptions'] = ['<script>alert(2)</script>']
        meta['notes'] = '<script>alert(5)</script>'
        meta['source_code'] = {'location': '<script>alert(6)</script>'}
        meta['config'] = {'<b>k</b>': '<img src=x onerror=alert(3)>'}
        meta['env_deps'] = {'k': {'<i>n</i>': '<script>alert(4)</script>'}}
        self.version.metadata = meta
        self.version.save()
        html = self.html()
        self.assertNotIn('<script>alert', html)
        self.assertNotIn('<img src=x', html)
        self.assertNotIn('<b>k</b>', html)
        self.assertNotIn('<i>n</i>', html)
        self.assertIn('&lt;script&gt;alert(2)&lt;/script&gt;', html)

    def test_existing_content_is_still_present(self):
        dataset = make_entity('default', 'dataset', 'ds-out', self.user, metadata={
            'name': 'ds-out', 'version': 'd7', 'data_format': 'parquet', 'description': 'output data',
        })
        EntityRelationship.objects.create(source=self.model_run, target=dataset, label='produced')
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertIn(
            reverse('project_dataset_detail', args=[
                self.project.pk, self.project_run.pk, self.model.pk, self.model_run.pk, dataset.pk,
            ]),
            html,
        )
        for text in ('ds-out', 'd7', 'parquet', 'output data'):
            self.assertIn(text, html, text)
        self.assertEqual([d['name'] for d in response.context['datasets']], ['ds-out'])
        self.assertIn(reverse('project_model_list', args=[self.project.pk]), html)
        self.assertIn(reverse('project_model_detail', args=[self.project.pk, self.model.pk]), html)
        self.assertIn(reverse('project_overview', args=[self.project.pk]), html)
        self.assertIn('breadcrumb', html)
        self.assertIn('Run Alpha', html)

    def test_run_without_datasets_or_metadata_renders(self):
        self.version.metadata = {}
        self.version.save()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'datasets yet')


class ProjectModelRunDetailActionsTest(TestCase):
    """Edit for Editors and above; Delete (in a centered modal) for Admins only; From Config for Contributors."""

    def setUp(self):
        self.project = make_entity('default', 'project', 'proj1', None)
        self.project_run = make_entity('default', 'project_run', 'run1', None)
        self.model = make_entity('default', 'model', 'dsgrid', None)
        self.model_run = make_entity('default', 'model_run', 'mr1', None, metadata={
            'name': 'mr1', 'description': 'run1', 'version': '1.0',
        })
        EntityRelationship.objects.create(source=self.project, target=self.project_run, label='runs')
        EntityRelationship.objects.create(source=self.project_run, target=self.model, label='requires')
        EntityRelationship.objects.create(source=self.model, target=self.model_run, label='performs')
        self.url = reverse('project_model_run_detail', args=[self.project.pk, self.model.pk, self.model_run.pk])
        self.edit_url = reverse('project_model_run_update', args=[self.project.pk, self.model_run.pk])
        self.delete_url = reverse('project_model_run_delete', args=[self.project.pk, self.model.pk, self.model_run.pk])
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

    def test_edit_hidden_from_viewer_and_contributor(self):
        for username in ('viewer', 'contrib'):
            response = self.get(username)
            self.assertNotContains(response, self.edit_url)
            self.assertFalse(response.context['is_editor'], username)
            self.assertNotContains(response, 'fa-gear')
            self.assertNotContains(response, 'Edit Model Run')

    def test_edit_visible_to_editor_and_admin(self):
        for username in ('editor', 'admin'):
            response = self.get(username)
            self.assertContains(response, f'href="{self.edit_url}"')
            self.assertContains(response, 'Edit Model Run')
            self.assertTrue(response.context['is_editor'], username)

    def test_delete_only_for_admin(self):
        for username in ('viewer', 'contrib', 'editor'):
            response = self.get(username)
            self.assertNotContains(response, self.delete_url)
            self.assertNotContains(response, 'deleteRunModal')
            self.assertNotContains(response, 'Danger Zone')
        response = self.get('admin')
        self.assertContains(response, self.delete_url)
        self.assertContains(response, 'Danger Zone')
        self.assertContains(response, 'modal-dialog modal-dialog-centered')
        self.assertContains(response, 'id="deleteRunModal"')

    def test_edit_link_uses_the_ifac_kind_label(self):
        call_command('sync_families', verbosity=0)
        for entity in (self.project, self.project_run, self.model, self.model_run):
            entity.family = 'ifac'
            entity.save()
        self.client.force_login(self.users['editor'])
        session = self.client.session
        session['active_family'] = 'ifac'  # page labels follow the session's active family
        session.save()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Edit Tool Run')
        self.assertContains(response, f'href="{self.edit_url}"')

    def test_add_dataset_menu_is_for_contributors_and_above(self):
        config_link = f'anchor={self.model_run.pk}&amp;kind=dataset'
        self.assertNotContains(self.get('viewer'), 'kind=dataset')
        for username in ('contrib', 'editor', 'admin'):
            self.assertContains(self.get(username), config_link.replace('&amp;', '&'))
