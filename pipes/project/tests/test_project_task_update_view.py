import json
import re

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from pipes.domain.helpers.entity_form import build_entity_form_fields
from pipes.domain.helpers.entity_update import apply_update, metadata_fingerprint, plan_hash, plan_update, user_can_update
from pipes.domain.models import EntityRelationship, EntityVersion
from pipes.domain.tests.form_helpers import post_from_fields
from pipes.family.contrib.default.schemas.task import TaskSchema
from pipes.project.tests.test_project_dataset_update_view import make_dataset
from pipes.project.tests.test_project_model_run_update_view import make_model_run, valid_model_run_meta
from pipes.project.tests.test_project_model_update_view import make_model, make_run
from pipes.project.tests.test_project_update_view import (
    bind,
    make_entity,
    message_texts,
    stored_metadata,
    valid_project_meta,
)

User = get_user_model()

STALE_MESSAGE = 'This task changed since you opened it. Reload and try again.'


def valid_task_meta(**over):
    meta = {
        'name': 'QAQC Load',
        'label': 'QAQC',
        'description': 'Check the load profile',
        'assignee': {
            'email': 'ann@example.org', 'first_name': 'Ann',
            'last_name': 'Lee', 'organization': 'Org',
        },
        'status': 'PENDING',
        'steps': [
            {'name': 'Load', 'description': 'Read the file'},
            {'name': 'Check', 'description': 'Compare totals'},
        ],
        'scheduled_start': '2026-03-01T00:00:00',
        'scheduled_end': '2026-03-15T09:30:00',
        'completion_date': None,
        'input_datasets': ['load_profile', 'weather'],
        'input_parameters': {'tolerance': 0.05, 'regions': ['east', 'west']},
        'output_datasets': ['load_checked'],
        'output_values': {'passed': True, 'detail': {'rows': 8760}},
        'logs': 's3://logs/qaqc',
        'notes': 'first pass',
    }
    meta.update(over)
    return meta


def make_task(dataset, meta=None, family='default'):
    task = make_entity(
        family=family, kind='task',
        meta=valid_task_meta() if meta is None else meta,
    )
    EntityRelationship.objects.create(source=dataset, target=task, label='used')
    return task


class TaskUpdateTestBase(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.project = make_entity(meta=valid_project_meta())
        self.run = make_run(self.project)
        self.model = make_model(self.run)
        self.model_run = make_model_run(self.model)
        self.dataset = make_dataset(self.model_run)
        self.meta = valid_task_meta()
        self.task = make_task(self.dataset, self.meta)
        # Collaborators are bound to the PROJECT; the task has no bindings of its own.
        self.editor = User.objects.create_user(username='ed', password='pass', email='ed@x.com')
        bind(self.editor, self.project, 'Editor', 3)
        self.url = reverse('project_task_update', args=[self.project.pk, self.task.pk])
        self.detail_url = reverse('project_task_detail', args=[self.project.pk, self.task.pk])
        self.client.force_login(self.editor)

    def form_post(self, meta=None, extra=None, **overrides):
        meta = self.meta if meta is None else meta
        data = post_from_fields(build_entity_form_fields(meta, TaskSchema))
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
            data['plan_hash'] = plan_hash(plan_update(self.task, json.loads(proposed_json)))
        return self.client.post(self.url, data)


class ProjectTaskUpdateAccessTest(TaskUpdateTestBase):
    def test_route(self):
        self.assertEqual(self.url, f'/project/{self.project.pk}/tasks/{self.task.pk}/update/')
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(
            self.client.get(reverse('project_task_list', args=[self.project.pk])).status_code, 200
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

    def test_a_contributor_can_neither_edit_nor_delete_a_task(self):
        contributor = User.objects.create_user(username='contrib', password='pass')
        bind(contributor, self.project, 'Contributor', 2)
        self.client.force_login(contributor)
        delete_url = reverse('project_task_delete', args=[self.project.pk, self.task.pk])
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {}).status_code, 403)
        self.assertEqual(self.client.post(delete_url).status_code, 403)
        self.assertEqual(stored_metadata(self.task), self.meta)
        self.assertTrue(type(self.task).objects.filter(pk=self.task.pk).exists())

    def test_editing_and_deleting_a_task_both_need_editor_level(self):
        contributor = User.objects.create_user(username='contrib', password='pass')
        bind(contributor, self.project, 'Contributor', 2)
        self.assertFalse(user_can_update(contributor, self.task, 3))
        self.assertTrue(user_can_update(contributor, self.task, 2))
        self.assertTrue(user_can_update(self.editor, self.task, 3))
        self.assertFalse(user_can_update(self.editor, self.task, 4))
        self.assertEqual(self.client.get(self.url).status_code, 200)
        delete = self.client.post(reverse('project_task_delete', args=[self.project.pk, self.task.pk]))
        self.assertEqual(delete.status_code, 302)
        self.assertFalse(type(self.task).objects.filter(pk=self.task.pk).exists())

    def test_user_with_no_binding_gets_403(self):
        stranger = User.objects.create_user(username='nobody', password='pass')
        self.client.force_login(stranger)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_task_of_another_project_is_404(self):
        other = make_entity(meta=valid_project_meta(name='Other'))
        bind(self.editor, other, 'Editor', 3)
        url = reverse('project_task_update', args=[other.pk, self.task.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {}).status_code, 404)

    def test_404_comes_before_the_permission_check(self):
        other = make_entity(meta=valid_project_meta(name='Other'))
        stranger = User.objects.create_user(username='nobody', password='pass')
        self.client.force_login(stranger)
        url = reverse('project_task_update', args=[other.pk, self.task.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_non_task_entity_is_404(self):
        for entity in (self.model, self.run, self.model_run, self.dataset):
            url = reverse('project_task_update', args=[self.project.pk, entity.pk])
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_non_project_in_project_slot_is_404(self):
        url = reverse('project_task_update', args=[self.run.pk, self.task.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_a_task_outside_the_project_tree_is_404(self):
        orphan = make_entity(kind='task', meta=valid_task_meta(name='Orphan'))
        url = reverse('project_task_update', args=[self.project.pk, orphan.pk])
        self.assertEqual(self.client.get(url).status_code, 404)


class ProjectTaskUpdateGetTest(TaskUpdateTestBase):
    def test_get_renders_every_task_schema_field(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertEqual(len(response.context['fields']), len(TaskSchema.model_fields))
        by_name = {f.name: f for f in response.context['fields']}
        self.assertEqual(by_name['assignee'].widget, 'group')
        self.assertEqual(by_name['source_code'].widget, 'group')
        self.assertEqual(by_name['status'].widget, 'select')
        self.assertEqual(by_name['steps'].widget, 'rows')
        for name in ('scheduled_start', 'scheduled_end', 'completion_date'):
            self.assertEqual(by_name[name].widget, 'date', name)
        for name in ('input_datasets', 'output_datasets'):
            self.assertEqual(by_name[name].widget, 'list', name)
        for name in ('input_parameters', 'output_values'):
            self.assertEqual(by_name[name].widget, 'dict', name)
        body = response.content.decode()
        for name in (
            'name', 'label', 'description', 'logs', 'notes', 'scheduled_start',
            'scheduled_end', 'completion_date',
            'assignee.email', 'assignee.first_name', 'assignee.last_name',
            'assignee.organization',
            'source_code.location', 'source_code.branch', 'source_code.tag', 'source_code.image',
            'steps.0.name', 'steps.0.description', 'steps.1.name', 'steps.1.description',
        ):
            self.assertIn(f'name="{name}"', body, name)
        for name in ('input_datasets', 'output_datasets', 'input_parameters', 'output_values'):
            self.assertRegex(body, rf'<textarea[^>]*name="{re.escape(name)}"', name)

    def test_status_is_a_select_with_the_four_values_and_no_empty_option(self):
        body = self.client.get(self.url).content.decode()
        select = re.search(r'<select[^>]*name="status"[^>]*>(.*?)</select>', body, re.DOTALL)
        self.assertIsNotNone(select)
        options = re.findall(r'<option value="([^"]*)"([^>]*)>', select.group(1))
        self.assertEqual(
            [value for value, _ in options], ['PENDING', 'RUNNING', 'SUCCESS', 'FAILURE']
        )
        self.assertEqual([v for v, attrs in options if 'selected' in attrs], ['PENDING'])
        self.assertRegex(body, r'<label[^>]*for="id_status"')
        self.assertNotRegex(body, r'<input[^>]*name="status"')

    def test_steps_rows_have_a_remove_button_and_a_blank_template_row(self):
        body = self.client.get(self.url).content.decode()
        self.assertEqual(body.count('data-remove-row aria-label="Remove steps row"'), 3)
        self.assertIn('data-add-row="steps"', body)
        template = re.search(r'<template data-row-template="steps">(.*?)</template>', body, re.DOTALL)
        self.assertIsNotNone(template)
        self.assertIn('name="steps.__INDEX__.name"', template.group(1))
        self.assertIn('name="steps.__INDEX__.description"', template.group(1))

    def test_optional_dates_and_prefilled_values(self):
        body = self.client.get(self.url).content.decode()
        self.assertRegex(body, r'name="scheduled_start"[^>]*value="2026-03-01"')
        self.assertRegex(body, r'name="scheduled_end"[^>]*value="2026-03-15T09:30:00"')
        self.assertRegex(body, r'name="completion_date"[^>]*value=""')
        for text in ('QAQC', 'ann@example.org', 'Compare totals', 'load_profile', 'tolerance', 's3://logs/qaqc'):
            self.assertIn(text, body, text)

    def test_cancel_and_breadcrumbs_use_the_task_detail(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['cancel_url'], self.detail_url)
        self.assertEqual(response.context['breadcrumbs'], [
            ('Project Space', reverse('project_space')),
            ('Projects', reverse('project_list')),
            (f'Project [{self.project.name}]', reverse('project_overview', args=[self.project.pk])),
            ('Tasks', reverse('project_task_list', args=[self.project.pk])),
            (f'Task [{self.task.name}]', self.detail_url),
            ('Update', None),
        ])

    def test_sidebar_uses_the_project_and_highlights_tasks(self):
        response = self.client.get(self.url)
        body = response.content.decode()
        self.assertEqual(response.context['sidebar_entity'], self.project)
        tasks_link = re.search(
            rf'<a href="/project/{self.project.pk}/tasks/" class="nav-link ([^"]*)"', body
        )
        self.assertIsNotNone(tasks_link)
        self.assertIn('active', tasks_link.group(1))
        overview_link = re.search(
            rf'<a href="/project/{self.project.pk}/overview/" class="nav-link ([^"]*)"', body
        )
        self.assertNotIn('active', overview_link.group(1))

    def test_tasks_sidebar_item_is_active_on_the_task_detail_page(self):
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, 200)
        tasks_link = re.search(
            rf'<a href="/project/{self.project.pk}/tasks/" class="nav-link ([^"]*)"',
            response.content.decode(),
        )
        self.assertIsNotNone(tasks_link)
        self.assertIn('active', tasks_link.group(1))

    def test_absent_optional_source_code_group_stays_absent_when_untouched(self):
        self.assertNotIn('source_code', self.meta)
        response = self.review_response()
        self.assertIn('No changes to apply.', message_texts(response))
        self.assertNotIn('source_code', stored_metadata(self.task))
        body = self.client.get(self.url).content.decode()
        self.assertIn('name="source_code.location"', body)


class ProjectTaskUpdateReviewTest(TaskUpdateTestBase):
    def test_untouched_review_changes_nothing(self):
        response = self.review_response()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertIn('No changes to apply.', message_texts(response))
        self.assertEqual(stored_metadata(self.task), self.meta)

    def test_untouched_review_is_identity_for_a_sparse_task(self):
        sparse = {'name': 'Bare', 'label': 'L'}
        EntityVersion.objects.filter(entity=self.task).update(metadata=sparse)
        response = self.client.post(self.url, self.form_post(meta=sparse))
        self.assertIn('No changes to apply.', message_texts(response))
        self.assertEqual(stored_metadata(self.task), sparse)

    def test_change_status_apply_redirects_and_records_the_editor(self):
        review = self.review_response(status='RUNNING')
        self.assertEqual(review.status_code, 200)
        self.assertEqual(review.context['mode'], 'review')
        fields = {row['field'] for row in review.context['plan']['change_summary']}
        self.assertEqual(fields, {'status'})
        self.assertEqual(stored_metadata(self.task), self.meta)
        proposed = json.loads(review.context['proposed_json'])
        self.assertEqual(proposed['status'], 'RUNNING')
        self.assertEqual(proposed['steps'], self.meta['steps'])

        response = self.apply_post(review.context['proposed_json'])
        self.assertRedirects(response, self.detail_url, fetch_redirect_response=False)
        self.assertEqual(stored_metadata(self.task), proposed)
        version = EntityVersion.objects.get(entity=self.task, is_current=True)
        self.assertEqual(version.updated_by, self.editor)
        self.assertIn('Task "QAQC Load" updated.', message_texts(response))

    def test_every_status_is_accepted(self):
        for status in ('PENDING', 'RUNNING', 'SUCCESS', 'FAILURE'):
            meta = stored_metadata(self.task)
            data = self.form_post(meta=meta, status=status, notes=f'to {status}')
            review = self.client.post(self.url, data)
            self.assertEqual(review.context['mode'], 'review', status)
            # Leaving SUCCESS (the SUCCESS -> FAILURE step) is a warning the user confirms.
            self.apply_post(review.context['proposed_json'], meta=meta, confirm=True)
            self.assertEqual(stored_metadata(self.task)['status'], status)

    def test_edit_steps_lists_and_dicts(self):
        review = self.review_response(
            extra=None,
            **{
                'steps.0.name': 'Load again',
                'input_datasets': 'a\nb\nc',
                'output_values': '{"passed": false, "n": 3}',
            },
        )
        self.assertEqual(review.context['mode'], 'review')
        self.apply_post(review.context['proposed_json'])
        stored = stored_metadata(self.task)
        self.assertEqual(stored['steps'][0], {'name': 'Load again', 'description': 'Read the file'})
        self.assertEqual(stored['input_datasets'], ['a', 'b', 'c'])
        self.assertEqual(stored['output_values'], {'passed': False, 'n': 3})
        self.assertEqual(stored['input_parameters'], self.meta['input_parameters'])

    def test_add_and_remove_step_rows(self):
        data = self.form_post()
        for key in [k for k in data if k.startswith('steps.1.')]:
            del data[key]
        data['steps.2.name'] = 'Report'
        data['steps.2.description'] = 'Write up'
        review = self.client.post(self.url, data)
        self.apply_post(review.context['proposed_json'])
        self.assertEqual(
            stored_metadata(self.task)['steps'],
            [
                {'name': 'Load', 'description': 'Read the file'},
                {'name': 'Report', 'description': 'Write up'},
            ],
        )

    def test_filling_the_source_code_group_and_dates(self):
        review = self.review_response(
            extra={
                'source_code.location': 'https://example.org/repo.git',
                'source_code.branch': 'main',
            },
            completion_date='2026-04-01',
        )
        self.assertEqual(review.context['mode'], 'review')
        self.apply_post(review.context['proposed_json'])
        stored = stored_metadata(self.task)
        self.assertEqual(stored['source_code']['location'], 'https://example.org/repo.git')
        self.assertEqual(stored['completion_date'], '2026-04-01')
        self.assertEqual(stored['scheduled_start'], '2026-03-01T00:00:00')
        self.assertEqual(stored['scheduled_end'], '2026-03-15T09:30:00')

    def test_rename_syncs_the_entity_name_and_keeps_the_used_relationship(self):
        review = self.review_response(name='Renamed task')
        self.apply_post(review.context['proposed_json'])
        self.task.refresh_from_db()
        self.assertEqual(self.task.name, 'Renamed task')
        self.assertTrue(
            EntityRelationship.objects.filter(
                source=self.dataset, target=self.task, label='used'
            ).exists()
        )

    def test_editing_dataset_name_lists_never_touches_relationships(self):
        before = set(EntityRelationship.objects.values_list('source_id', 'target_id', 'label'))
        review = self.review_response(input_datasets='x\ny', output_datasets='')
        self.apply_post(review.context['proposed_json'])
        after = set(EntityRelationship.objects.values_list('source_id', 'target_id', 'label'))
        self.assertEqual(before, after)
        self.assertEqual(stored_metadata(self.task)['output_datasets'], [])

    def test_no_impact_warnings_for_a_task(self):
        review = self.review_response(status='SUCCESS')
        # A status change that does not leave SUCCESS is listed as info and needs no confirmation.
        self.assertEqual([i['impact'] for i in review.context['plan']['impacts']], ['info'])
        self.assertFalse(review.context['needs_confirm'])
        self.assertTrue(review.context['can_apply'])

    def test_invalid_status_is_a_validator_error_and_the_attempt_is_rerendered(self):
        response = self.review_response(status='DONE')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(response.context['errors'])
        self.assertEqual(stored_metadata(self.task), self.meta)
        body = response.content.decode()
        select = re.search(r'<select[^>]*name="status"[^>]*>(.*?)</select>', body, re.DOTALL)
        options = re.findall(r'<option value="([^"]*)"([^>]*)>', select.group(1))
        self.assertEqual(
            [value for value, _ in options],
            ['PENDING', 'RUNNING', 'SUCCESS', 'FAILURE', 'DONE'],
        )
        self.assertEqual([v for v, attrs in options if 'selected' in attrs], ['DONE'])

    def test_invalid_status_escapes_the_attempted_value(self):
        response = self.review_response(status='<script>alert(1)</script>')
        self.assertEqual(response.context['mode'], 'edit')
        body = response.content.decode()
        self.assertNotIn('<script>alert(1)</script>', body)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', body)

    def test_blank_status_over_a_stored_one_is_refused(self):
        # The form offers no empty option once a status is stored; a hand-made request still hits the validator.
        response = self.review_response(status='')
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(response.context['errors'])
        self.assertEqual(stored_metadata(self.task), self.meta)

    def test_blank_label_is_valid_because_the_schema_requires_only_the_key(self):
        review = self.review_response(label='')
        self.assertEqual(review.context['mode'], 'review')
        self.apply_post(review.context['proposed_json'])
        self.assertEqual(stored_metadata(self.task)['label'], '')

    def test_invalid_input_rerenders_with_errors_and_writes_nothing(self):
        cases = {
            'input_parameters not json': {'input_parameters': 'not json'},
            'output_values a list': {'output_values': '[1, 2]'},
            'bad assignee email': {'assignee.email': 'nope'},
            'bad date': {'scheduled_start': 'tomorrow'},
        }
        for label, overrides in cases.items():
            response = self.review_response(**overrides)
            self.assertEqual(response.status_code, 200, label)
            self.assertEqual(response.context['mode'], 'edit', label)
            self.assertTrue(response.context['errors'], label)
            self.assertEqual(stored_metadata(self.task), self.meta, label)

    def test_invalid_apply_writes_nothing(self):
        for key in ('name', 'label'):
            missing = valid_task_meta()
            del missing[key]
            response = self.apply_post(json.dumps(missing))
            self.assertEqual(response.status_code, 200, key)
            self.assertEqual(response.context['mode'], 'edit', key)
            self.assertTrue(response.context['errors'], key)
            self.assertEqual(stored_metadata(self.task), self.meta, key)
        response = self.apply_post(json.dumps(valid_task_meta(status='LOST')))
        self.assertEqual(response.context['mode'], 'edit')
        self.assertEqual(stored_metadata(self.task), self.meta)

    def test_stale_fingerprint_is_refused_on_review_and_apply(self):
        data = self.form_post(status='RUNNING')
        review = self.review_response(status='RUNNING')
        changed = dict(self.meta, notes='Changed elsewhere')
        EntityVersion.objects.filter(entity=self.task).update(metadata=changed)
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
            self.assertEqual(stored_metadata(self.task), changed)


class ProjectTaskUpdateGscTest(TestCase):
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
        self.dataset = make_dataset(self.model_run, family='gsc')
        self.meta = valid_task_meta(name='ITask')
        self.task = make_task(self.dataset, self.meta, family='gsc')
        self.editor = User.objects.create_user(username='ed', password='pass')
        bind(self.editor, self.project, 'Editor', 3)
        self.client.force_login(self.editor)
        self.url = reverse('project_task_update', args=[self.project.pk, self.task.pk])

    def test_gsc_task_renders_with_the_family_labels(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        crumbs = response.context['breadcrumbs']
        self.assertEqual(crumbs[-3], ('Tasks', reverse('project_task_list', args=[self.project.pk])))
        self.assertEqual(crumbs[-2][0], f'Task [{self.task.name}]')
        self.assertEqual(crumbs[-1], ('Update', None))
        self.assertEqual(response.context['label'], 'Task')
        self.assertRegex(response.content.decode(), r'<select[^>]*name="status"')

    def test_gsc_task_validates_and_applies(self):
        bad = self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': json.dumps(valid_task_meta(name='ITask', status='DONE')),
        })
        self.assertEqual(bad.context['mode'], 'edit')
        self.assertTrue(bad.context['errors'])
        self.assertEqual(stored_metadata(self.task), self.meta)

        response = self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': json.dumps(valid_task_meta(name='ITask', status='SUCCESS')),
        })
        self.assertRedirects(
            response,
            reverse('project_task_detail', args=[self.project.pk, self.task.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(stored_metadata(self.task)['status'], 'SUCCESS')


class ProjectTaskUpdateEmbedTest(TaskUpdateTestBase):
    def test_embed_get_renders_without_chrome_and_is_same_origin_framable(self):
        response = self.client.get(self.url + '?embed=1')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['X-Frame-Options'], 'SAMEORIGIN')
        self.assertTrue(response.context['embed'])
        body = response.content.decode()
        self.assertNotIn('breadcrumb', body)
        self.assertRegex(body, r'<select[^>]*name="status"')

    def test_embed_apply_returns_the_done_page(self):
        data = self.form_post(status='FAILURE', extra={'embed': '1'})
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
        self.assertEqual(stored_metadata(self.task)['status'], 'FAILURE')

    def test_plain_page_is_not_framable_from_other_origins(self):
        response = self.client.get(self.url)
        self.assertNotEqual(response.get('X-Frame-Options'), 'SAMEORIGIN')


class TaskApplyUpdateTest(TaskUpdateTestBase):
    """The update form and the pipeline drawer apply through `apply_update`, with the same validator."""

    def test_project_level_editor_applies_a_task_change(self):
        result = apply_update(self.task, valid_task_meta(status='RUNNING'), self.editor)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual(stored_metadata(self.task)['status'], 'RUNNING')

    def test_invalid_status_is_refused_and_writes_nothing(self):
        invalid = valid_task_meta(status='LOST')
        result = apply_update(self.task, invalid, self.editor)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, 'invalid')
        self.assertEqual(stored_metadata(self.task), self.meta)


class TaskFieldsDescriptorAPITest(TaskUpdateTestBase):
    def url_for(self, entity):
        return reverse('api_entity_fields', args=[entity.pk])

    def test_viewer_reads_a_task_and_cannot_edit(self):
        viewer = User.objects.create_user(username='vw', password='pass')
        bind(viewer, self.project, 'Viewer', 1)
        self.client.force_login(viewer)
        resp = self.client.get(self.url_for(self.task))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['kind'], 'task')
        self.assertFalse(data['can_edit'])
        status = next(f for f in data['fields'] if f['name'] == 'status')
        self.assertEqual(status['widget'], 'select')
        self.assertEqual(status['choices'], ['PENDING', 'RUNNING', 'SUCCESS', 'FAILURE'])
        self.assertEqual(status['value'], 'PENDING')
        self.assertEqual(status['display'], 'PENDING')
        others = [f for f in data['fields'] if f['name'] != 'status']
        self.assertTrue(all(f['choices'] == [] for f in others))

    def test_editor_can_edit_a_task(self):
        resp = self.client.get(self.url_for(self.task))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()['can_edit'])


class TaskCompleteNoteTest(TaskUpdateTestBase):
    """A task whose stored status is SUCCESS is Complete: the form says how to edit it (ADR 0038 §4)."""

    NOTE = 'This task is Complete (status SUCCESS). Its structural and key fields are locked; change the status first to edit them.'

    def set_status(self, status):
        meta = valid_task_meta(status=status)
        EntityVersion.objects.filter(entity=self.task, is_current=True).update(metadata=meta)
        self.meta = meta

    def test_the_note_shows_for_a_successful_task(self):
        self.set_status('SUCCESS')
        for suffix in ('', '?embed=1'):
            response = self.client.get(self.url + suffix)
            self.assertContains(response, self.NOTE, count=1)

    def test_the_note_shows_when_an_edit_page_is_re_rendered(self):
        self.set_status('SUCCESS')
        response = self.review_response(name='')
        self.assertEqual(response.context['mode'], 'edit')
        self.assertContains(response, self.NOTE, count=1)

    def test_the_note_is_absent_for_other_statuses(self):
        for status in ('RUNNING', 'PENDING', 'FAILURE'):
            self.set_status(status)
            self.assertNotContains(self.client.get(self.url), 'Complete (status SUCCESS)', msg_prefix=status)

    def test_the_note_is_absent_on_the_review_page(self):
        self.set_status('SUCCESS')
        review = self.review_response(status='RUNNING')
        self.assertEqual(review.context['mode'], 'review')
        self.assertNotContains(review, 'Complete (status SUCCESS)')

    def test_the_note_is_absent_for_other_kinds(self):
        self.model_run_url = reverse(
            'project_model_run_update', args=[self.project.pk, self.model_run.pk]
        )
        EntityVersion.objects.filter(entity=self.model_run, is_current=True).update(
            metadata=dict(self.model_run.current_version.metadata, status='SUCCESS')
        )
        self.assertNotContains(self.client.get(self.model_run_url), 'Complete (status SUCCESS)')
        model_url = reverse('project_model_update', args=[self.project.pk, self.model.pk])
        self.assertNotContains(self.client.get(model_url), 'Complete (status SUCCESS)')
