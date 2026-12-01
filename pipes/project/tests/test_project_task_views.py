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


class ProjectTaskViewsTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u1', password='pass')
        self.client.force_login(self.user)
        admin_role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        editor_role, _ = AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3})
        viewer_role, _ = AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})

        self.project = make_entity('default', 'project', 'proj1', self.user,
            metadata={'name': 'proj1', 'title': 'P', 'scheduled_start': '2025-01-01',
                      'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}})
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct,
            object_id=self.project.pk, role=admin_role,
        )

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
        self.task = make_entity('default', 'task', 'task1', self.user,
            metadata={
                'name': 'task1',
                'label': 'QAQC',
                'description': 'A test task',
                'status': 'PENDING',
                'steps': [],
                'input_datasets': [],
                'output_datasets': [],
                'input_parameters': {},
                'output_values': {},
                'logs': '',
                'notes': '',
            })

        EntityRelationship.objects.create(
            source=self.project, target=self.project_run, label='runs', created_by=self.user)
        EntityRelationship.objects.create(
            source=self.project_run, target=self.model, label='requires', created_by=self.user)
        EntityRelationship.objects.create(
            source=self.model, target=self.model_run, label='performs', created_by=self.user)
        EntityRelationship.objects.create(
            source=self.model_run, target=self.dataset, label='produced', created_by=self.user)
        EntityRelationship.objects.create(
            source=self.dataset, target=self.task, label='used', created_by=self.user)

        # Second user with no access
        self.other_user = User.objects.create_user(username='u2', password='pass')
        # Editor user for delete tests
        self.editor_user = User.objects.create_user(username='u3', password='pass')
        UserResourceBinding.objects.create(
            user=self.editor_user, content_type=ct,
            object_id=self.project.pk, role=editor_role,
        )
        # Viewer user
        self.viewer_user = User.objects.create_user(username='u4', password='pass')
        UserResourceBinding.objects.create(
            user=self.viewer_user, content_type=ct,
            object_id=self.project.pk, role=viewer_role,
        )

    # --- List view ---

    def test_list_get_200(self):
        url = reverse('project_task_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_list_unauthenticated_redirects(self):
        self.client.logout()
        url = reverse('project_task_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_list_no_permission_raises_403(self):
        self.client.force_login(self.other_user)
        url = reverse('project_task_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_list_viewer_can_view(self):
        self.client.force_login(self.viewer_user)
        url = reverse('project_task_list', kwargs={'pk': self.project.pk})
        self.assertEqual(self.client.get(url).status_code, 200)

    # --- Detail view ---

    def test_detail_get_200(self):
        url = reverse('project_task_detail', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_detail_no_permission_raises_403(self):
        self.client.force_login(self.other_user)
        url = reverse('project_task_detail', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_detail_task_not_in_project_raises_404(self):
        other_project = make_entity('default', 'project', 'other', self.user,
            metadata={'name': 'other', 'title': 'O', 'scheduled_start': '2025-01-01',
                      'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}})
        ct = ContentType.objects.get_for_model(Entity)
        admin_role = AccessRole.objects.get(name='Admin')
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct,
            object_id=other_project.pk, role=admin_role,
        )
        url = reverse('project_task_detail', kwargs={
            'project_pk': other_project.pk,
            'task_pk': self.task.pk,
        })
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_detail_delete_hidden_for_viewer(self):
        self.client.force_login(self.viewer_user)
        url = reverse('project_task_detail', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'deleteTaskModal')

    # --- Delete view ---

    def test_delete_removes_task_entity(self):
        url = reverse('project_task_delete', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Entity.objects.filter(pk=self.task.pk).exists())

    def test_delete_redirects_to_task_list(self):
        url = reverse('project_task_delete', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        response = self.client.post(url)
        self.assertRedirects(response, reverse('project_task_list', kwargs={'pk': self.project.pk}))

    def test_delete_editor_can_delete(self):
        self.client.force_login(self.editor_user)
        url = reverse('project_task_delete', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Entity.objects.filter(pk=self.task.pk).exists())

    def test_delete_viewer_forbidden(self):
        self.client.force_login(self.viewer_user)
        url = reverse('project_task_delete', kwargs={
            'project_pk': self.project.pk,
            'task_pk': self.task.pk,
        })
        self.assertEqual(self.client.post(url).status_code, 403)

    def test_delete_task_not_in_project_raises_404(self):
        other_project = make_entity('default', 'project', 'other2', self.user,
            metadata={'name': 'other2', 'title': 'O', 'scheduled_start': '2025-01-01',
                      'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}})
        ct = ContentType.objects.get_for_model(Entity)
        admin_role = AccessRole.objects.get(name='Admin')
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct,
            object_id=other_project.pk, role=admin_role,
        )
        url = reverse('project_task_delete', kwargs={
            'project_pk': other_project.pk,
            'task_pk': self.task.pk,
        })
        self.assertEqual(self.client.post(url).status_code, 404)

    # --- Inline tasks on dataset detail ---

    def test_dataset_detail_empty_tasks_message(self):
        # dataset with no tasks
        dataset2 = make_entity('default', 'dataset', 'ds2', self.user,
            metadata={'name': 'ds2', 'version': '1.0', 'description': '',
                      'scenarios': [], 'registration_author': {'email': 'a@b.com'},
                      'source_code': {'location': ''}})
        EntityRelationship.objects.create(
            source=self.model_run, target=dataset2, label='produced', created_by=self.user)
        url = reverse('project_dataset_detail', kwargs={
            'project_pk': self.project.pk,
            'run_pk': self.project_run.pk,
            'model_pk': self.model.pk,
            'model_run_pk': self.model_run.pk,
            'ds_pk': dataset2.pk,
        })
        response = self.client.get(url)
        self.assertNotContains(response, 'task1')
        self.assertContains(response, 'No tasks yet')


RICH_TASK_META = {
    'name': 'task-rich',
    'label': 'QAQC-label',
    'description': 'A rich task. ' + 'Long description text. ' * 100,
    'assignee': {
        'email': 'ann@example.org', 'first_name': 'Ann', 'last_name': 'Lee', 'organization': 'Acme Labs',
    },
    'status': 'RUNNING',
    'steps': [
        {'name': 'step-load', 'description': 'Read the file'},
        {'name': 'step-check', 'description': 'Compare totals'},
    ],
    'scheduled_start': '2026-03-01T00:00:00',
    'scheduled_end': '2026-03-15T09:30:00',
    'completion_date': '2026-03-20T00:00:00',
    'source_code': {
        'location': 'https://example.org/task-repo.git',
        'branch': 'feature-task',
        'tag': 'v9.1-tag',
        'image': 'registry.example.org/task:9',
    },
    'input_datasets': ['in-ds-one', 'in-ds-two'],
    'input_parameters': {'tolerance': 0.05, 'regions': ['east-r', 'west-r'], 'nested': {'deep': 'deep-param'}},
    'output_datasets': ['out-ds-one'],
    'output_values': {'passed': True, 'detail': {'rows': 8760}},
    'logs': 's3://logs/qaqc-run',
    'notes': 'first pass notes',
}


def _role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class TaskDetailBase(TestCase):
    def build(self, metadata=None):
        self.project = make_entity('default', 'project', 'proj1', None)
        self.project_run = make_entity('default', 'project_run', 'run1', None)
        self.model = make_entity('default', 'model', 'dsgrid', None)
        self.model_run = make_entity('default', 'model_run', 'mr1', None)
        self.dataset = make_entity('default', 'dataset', 'ds1', None)
        self.task = Entity.objects.create(family='default', kind='task', name='task-rich')
        self.version = EntityVersion.objects.create(
            entity=self.task, version=1, is_current=True,
            metadata=dict(metadata if metadata is not None else RICH_TASK_META),
        )
        EntityRelationship.objects.create(source=self.project, target=self.project_run, label='runs')
        EntityRelationship.objects.create(source=self.project_run, target=self.model, label='requires')
        EntityRelationship.objects.create(source=self.model, target=self.model_run, label='performs')
        EntityRelationship.objects.create(source=self.model_run, target=self.dataset, label='produced')
        EntityRelationship.objects.create(source=self.dataset, target=self.task, label='used')
        self.url = reverse('project_task_detail', args=[self.project.pk, self.task.pk])
        self.edit_url = reverse('project_task_update', args=[self.project.pk, self.task.pk])
        self.delete_url = reverse('project_task_delete', args=[self.project.pk, self.task.pk])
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


class ProjectTaskDetailRichDisplayTest(TaskDetailBase):
    """The page shows every TaskSchema field through the shared display component."""

    def setUp(self):
        self.build()

    def html(self):
        return self.get('viewer').content.decode()

    def test_every_task_schema_field_is_visible(self):
        html = self.html()
        for text in (
            'task-rich', 'QAQC-label', 'RUNNING',
            'ann@example.org', 'Ann', 'Lee', 'Acme Labs',                           # assignee group
            'step-load', 'Read the file', 'step-check', 'Compare totals',           # steps table
            '2026-03-01', '2026-03-15', '2026-03-20',                               # dates
            'https://example.org/task-repo.git', 'feature-task', 'v9.1-tag',        # source_code group
            'registry.example.org/task:9',
            '>in-ds-one</li>', '>in-ds-two</li>', '>out-ds-one</li>',               # dataset lists
            'tolerance', '0.05', 'regions', 'east-r', 'west-r', 'deep-param',       # input_parameters, nested
            'passed', 'rows', '8760',                                               # output_values, nested
            's3://logs/qaqc-run', 'first pass notes',
        ):
            self.assertIn(text, html, text)

    def test_steps_render_as_a_table(self):
        sections = {s['key']: s for s in self.get('viewer').context['entity_view']['sections']}
        self.assertEqual(sections['steps']['kind'], 'table')
        self.assertEqual(len(sections['steps']['rows']), 2)

    def test_source_code_shows_the_real_schema_fields(self):
        html = self.html()
        for label in ('Location', 'Branch', 'Tag', 'Image'):
            self.assertIn(f'>{label}</td>', html, label)

    def test_odd_stored_shapes_still_render(self):
        self.version.metadata = dict(
            RICH_TASK_META, steps='not rows', assignee='not a group', input_datasets={'x': 1}, output_values='text',
            status=7,
        )
        self.version.save()
        html = self.html()
        self.assertIn('class="entity-view"', html)
        self.assertIn('not rows', html)
        for label in ('Input datasets', 'Output values', 'Scheduled start'):
            self.assertIn(label, html, label)

    def test_sections_use_the_shared_component_and_no_field_is_repeated(self):
        response = self.get('viewer')
        keys = [s['key'] for s in response.context['entity_view']['sections']]
        for key in ('assignee', 'steps', 'source_code', 'input_datasets', 'input_parameters',
                    'output_datasets', 'output_values'):
            self.assertIn(key, keys)
        html = response.content.decode()
        self.assertIn('class="entity-view"', html)
        self.assertEqual(html.count(RICH_TASK_META['description']), 1)
        self.assertEqual(html.count('QAQC-label'), 1)
        self.assertEqual(html.count('ann@example.org'), 1)
        self.assertEqual(html.count('feature-task'), 1)
        self.assertEqual(html.count('Read the file'), 1)
        self.assertEqual(html.count('in-ds-one'), 1)
        self.assertEqual(html.count('deep-param'), 1)
        self.assertEqual(html.count('s3://logs/qaqc-run'), 1)
        self.assertEqual(html.count('first pass notes'), 1)
        self.assertEqual(html.count('2026-03-20'), 1)

    def test_header_keeps_the_coloured_status_badge(self):
        html = self.html()
        self.assertIn('class="badge" style="background-color:#0079C2;">RUNNING</span>', html)

    def test_status_badge_colours(self):
        for status, colour in (('SUCCESS', '#7DA544'), ('PENDING', '#FFC423'), ('FAILURE', '#dc3545')):
            self.version.metadata = dict(RICH_TASK_META, status=status)
            self.version.save()
            self.assertIn(f'background-color:{colour}', self.html(), status)

    def test_long_description_is_not_truncated(self):
        self.assertIn(RICH_TASK_META['description'], self.html())

    def test_user_text_is_escaped(self):
        meta = dict(RICH_TASK_META)
        meta['name'] = '<script>alert(1)</script>'
        meta['label'] = '<script>alert(7)</script>'
        meta['assignee'] = dict(meta['assignee'], first_name='<script>alert(2)</script>')
        meta['steps'] = [{'name': '<script>alert(3)</script>', 'description': '<script>alert(8)</script>'}]
        meta['input_datasets'] = ['<script>alert(9)</script>']
        meta['source_code'] = {'location': '<script>alert(6)</script>'}
        meta['input_parameters'] = {'<b>k</b>': '<img src=x onerror=alert(4)>'}
        meta['output_values'] = {'k': {'<i>n</i>': '<script>alert(5)</script>'}}
        meta['logs'] = '<script>alert(10)</script>'
        meta['notes'] = '<script>alert(11)</script>'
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
        response = self.get('viewer')
        html = response.content.decode()
        self.assertIn('Context', html)
        self.assertIn(
            reverse('project_dataset_detail', args=[
                self.project.pk, self.project_run.pk, self.model.pk, self.model_run.pk, self.dataset.pk,
            ]), html)
        self.assertIn(reverse('project_run_detail', args=[self.project.pk, self.project_run.pk]), html)
        self.assertIn(reverse('project_model_detail', args=[self.project.pk, self.model.pk]), html)
        self.assertIn(
            reverse('project_model_run_detail', args=[self.project.pk, self.model.pk, self.model_run.pk]), html)
        self.assertIn(reverse('project_task_list', args=[self.project.pk]), html)
        self.assertIn(reverse('project_overview', args=[self.project.pk]), html)
        self.assertIn('breadcrumb', html)

    def test_task_without_metadata_renders(self):
        self.version.metadata = {}
        self.version.save()
        self.get('viewer')

    def test_superuser_sees_everything(self):
        root = User.objects.create_superuser(username='root', password='pass')
        self.client.force_login(root)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['is_editor'])
        self.assertContains(response, f'href="{self.edit_url}"')
        self.assertContains(response, self.delete_url)
        self.assertContains(response, 'deleteTaskModal')


class ProjectTaskDetailActionsTest(TaskDetailBase):
    """Edit and Delete (in a centered modal) for Editors and above."""

    def setUp(self):
        self.build()

    def test_actions_hidden_from_viewer_and_contributor(self):
        for username in ('viewer', 'contrib'):
            response = self.get(username)
            self.assertNotContains(response, self.edit_url)
            self.assertNotContains(response, self.delete_url)
            self.assertNotContains(response, 'fa-gear')
            self.assertNotContains(response, 'Edit Task')
            self.assertNotContains(response, 'deleteTaskModal')
            self.assertNotContains(response, 'Danger Zone')
            self.assertFalse(response.context['is_editor'], username)

    def test_edit_and_delete_visible_to_editor_and_admin(self):
        for username in ('editor', 'admin'):
            response = self.get(username)
            self.assertContains(response, f'href="{self.edit_url}"')
            self.assertContains(response, 'Edit Task')
            self.assertContains(response, self.delete_url)
            self.assertContains(response, 'Danger Zone')
            self.assertContains(response, 'modal-dialog modal-dialog-centered')
            self.assertContains(response, 'id="deleteTaskModal"')
            self.assertTrue(response.context['is_editor'], username)
