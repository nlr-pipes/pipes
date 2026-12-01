import json
import re
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.domain.impact import ImpactPlan
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.contrib.default.schemas.project import ProjectSchema
from pipes.family.models import Family
from pipes.project.helpers.entity_form import build_entity_form_fields
from pipes.project.helpers.entity_update import metadata_fingerprint
from pipes.project.tests.form_helpers import post_from_fields

User = get_user_model()

VALIDATORS = {
    'default': 'pipes.family.contrib.default.validators.DefaultValidator',
    'ifac': 'pipes.family.contrib.ifac.validators.IfacValidator',
}

STALE_MESSAGE = 'This project changed since you opened it. Reload and try again.'


def ensure_family(name):
    Family.objects.get_or_create(
        name=name,
        defaults={'display_name': name.title(), 'validator': VALIDATORS[name]},
    )


def valid_project_meta(**over):
    meta = {
        'name': 'P',
        'title': 'Project P',
        'description': 'A project',
        'owner': {'email': 'o@x.com', 'first_name': 'O', 'last_name': 'Wner'},
        'scheduled_start': '2026-01-01',
        'scheduled_end': '2027-01-01',
        'assumptions': [],
        'requirements': [],
        'scenarios': [],
        'sensitivities': [],
        'milestones': [],
    }
    meta.update(over)
    return meta


def make_entity(family='default', kind='project', meta=None):
    meta = valid_project_meta() if meta is None else meta
    entity = Entity.objects.create(family=family, kind=kind, name=meta.get('name', 'E'))
    EntityVersion.objects.create(entity=entity, version=1, metadata=meta, is_current=True)
    return entity


def bind(user, entity, role_name, level):
    role, _ = AccessRole.objects.get_or_create(name=role_name, defaults={'level': level})
    UserResourceBinding.objects.create(
        user=user,
        content_type=ContentType.objects.get_for_model(Entity),
        object_id=entity.pk,
        role=role,
    )


def stored_metadata(entity):
    return EntityVersion.objects.get(entity=entity, is_current=True).metadata


def message_texts(response):
    return [str(m) for m in get_messages(response.wsgi_request)]


class ProjectUpdateViewTest(TestCase):
    def setUp(self):
        ensure_family('default')
        ensure_family('ifac')
        self.meta = valid_project_meta()
        self.project = make_entity(meta=self.meta)
        self.editor = User.objects.create_user(username='ed', password='pass', email='ed@x.com')
        bind(self.editor, self.project, 'Editor', 3)
        self.url = reverse('project_update', args=[self.project.pk])
        self.client.force_login(self.editor)

    def form_post(self, extra=None, meta=None, **overrides):
        meta = self.meta if meta is None else meta
        data = post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        data['fingerprint'] = metadata_fingerprint(meta)
        data['action'] = 'review'
        data.update(overrides)
        data.update(extra or {})
        return data

    def review_response(self, **overrides):
        return self.client.post(self.url, self.form_post(**overrides))

    # -- access ------------------------------------------------------------

    def test_anonymous_redirects_to_login(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login', response['Location'])

    def test_viewer_and_contributor_get_403(self):
        for name, level in (('Viewer', 1), ('Contributor', 2)):
            user = User.objects.create_user(username=name.lower(), password='pass')
            bind(user, self.project, name, level)
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 403, name)
            self.assertEqual(self.client.post(self.url, {}).status_code, 403, name)

    def test_editor_and_superuser_get_200(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)
        admin = User.objects.create_superuser(username='root', password='pass', email='r@x.com')
        self.client.force_login(admin)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_non_project_entity_is_404(self):
        run = make_entity(
            kind='project_run',
            meta={'name': 'R', 'scheduled_start': '2026-02-01', 'scheduled_end': '2026-12-01'},
        )
        bind(self.editor, run, 'Editor', 3)
        response = self.client.get(reverse('project_update', args=[run.pk]))
        self.assertEqual(response.status_code, 404)

    # -- GET ---------------------------------------------------------------

    def test_get_renders_every_schema_field(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertEqual(len(response.context['fields']), len(ProjectSchema.model_fields))
        body = response.content.decode()
        self.assertIn('name="owner.email"', body)
        self.assertIn('name="scheduled_start"', body)
        self.assertIn('name="milestones.__INDEX__.name"', body)

    # -- review ------------------------------------------------------------

    def test_review_with_no_changes_stays_in_edit_and_says_so(self):
        response = self.review_response()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertIn('No changes to apply.', message_texts(response))
        self.assertEqual(stored_metadata(self.project), self.meta)

    def test_review_with_change_shows_summary_and_does_not_write(self):
        response = self.review_response(description='A changed description')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'review')
        self.assertEqual(response.context['plan']['change_summary'][0]['field'], 'description')
        self.assertIn('proposed_json', response.content.decode())
        self.assertEqual(stored_metadata(self.project), self.meta)

    def test_review_shrinking_end_shows_downstream_warning_and_allows_apply(self):
        run = make_entity(
            kind='project_run',
            meta={'name': 'R', 'scheduled_start': '2026-02-01', 'scheduled_end': '2026-12-01'},
        )
        EntityRelationship.objects.create(source=self.project, target=run, label='runs')
        response = self.review_response(scheduled_end='2026-06-01')
        self.assertEqual(response.context['mode'], 'review')
        impacts = response.context['plan']['impacts']
        self.assertEqual(len(impacts), 1)
        self.assertEqual(impacts[0]['impact'], 'warning')
        self.assertTrue(response.context['can_apply'])

    def test_review_with_unparsable_date_rerenders_with_attempted_value(self):
        response = self.review_response(scheduled_end='not-a-date')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(response.context['errors'])
        self.assertIn('not-a-date', response.content.decode())
        self.assertEqual(stored_metadata(self.project), self.meta)

    def test_review_blank_name_and_end_before_start_report_errors(self):
        response = self.review_response(name='')
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(response.context['errors'])
        response = self.review_response(scheduled_start='2028-01-01')
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(
            any('before' in e for e in response.context['errors']),
            response.context['errors'],
        )
        self.assertEqual(stored_metadata(self.project), self.meta)

    # -- apply -------------------------------------------------------------

    def test_apply_persists_syncs_name_and_redirects_to_overview(self):
        review = self.review_response(name='Renamed', description='New text')
        self.assertEqual(review.context['mode'], 'review')
        proposed_json = review.context['proposed_json']
        response = self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': proposed_json,
        })
        self.assertRedirects(
            response, reverse('project_overview', args=[self.project.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(stored_metadata(self.project), json.loads(proposed_json))
        self.assertEqual(stored_metadata(self.project)['description'], 'New text')
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, 'Renamed')
        self.assertIn('Project "Renamed" updated.', message_texts(response))

    def test_stale_fingerprint_is_refused_on_review_and_apply(self):
        data = self.form_post(description='Edited')
        review = self.review_response(description='Edited')
        proposed_json = review.context['proposed_json']
        changed = dict(self.meta, title='Changed elsewhere')
        EntityVersion.objects.filter(entity=self.project).update(metadata=changed)

        for payload in (
            data,
            {'action': 'apply', 'fingerprint': data['fingerprint'], 'proposed_json': proposed_json},
        ):
            response = self.client.post(self.url, payload)
            self.assertRedirects(response, self.url, fetch_redirect_response=False)
            self.assertIn(STALE_MESSAGE, message_texts(response))
            self.assertEqual(stored_metadata(self.project), changed)

    def test_apply_refused_on_conflict(self):
        review = self.review_response(description='Edited')
        plan = ImpactPlan(entity=self.project, change_summary=[], impacts=[], can_apply=False)
        with mock.patch('pipes.project.helpers.entity_update.ImpactAnalyzer') as analyzer:
            analyzer.return_value.analyze.return_value = plan
            response = self.client.post(self.url, {
                'action': 'apply',
                'fingerprint': metadata_fingerprint(self.meta),
                'proposed_json': review.context['proposed_json'],
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'review')
        self.assertFalse(response.context['can_apply'])
        self.assertEqual(stored_metadata(self.project), self.meta)

    def test_apply_with_bad_json_returns_to_edit_with_error(self):
        response = self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': '{not json',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(response.context['errors'])
        self.assertEqual(stored_metadata(self.project), self.meta)

    # -- back to edit / unknown action -------------------------------------

    def test_back_to_edit_keeps_attempted_values(self):
        proposed = dict(self.meta, description='Attempted wording')
        response = self.client.post(self.url, {
            'action': 'edit',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': json.dumps(proposed),
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertIn('Attempted wording', response.content.decode())

    def test_unknown_action_is_400(self):
        response = self.client.post(self.url, self.form_post(action='explode'))
        self.assertEqual(response.status_code, 400)

    # -- families and escaping ---------------------------------------------

    def test_ifac_project_form_renders_and_apply_validates(self):
        meta = valid_project_meta(name='IP')
        project = make_entity(family='ifac', meta=meta)
        bind(self.editor, project, 'Editor', 3)
        url = reverse('project_update', args=[project.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.post(url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(meta),
            'proposed_json': json.dumps({'name': ''}),
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertTrue(response.context['errors'])
        self.assertEqual(stored_metadata(project), meta)

    def test_markup_is_escaped_and_unknown_keys_survive(self):
        meta = valid_project_meta(description='<script>x</script>', custom={'a': 1})
        EntityVersion.objects.filter(entity=self.project).update(metadata=meta)
        response = self.client.get(self.url)
        body = response.content.decode()
        self.assertIn('&lt;script&gt;', body)
        self.assertNotIn('<script>x</script>', body)

        review = self.client.post(self.url, self.form_post(meta=meta, title='Edited title'))
        self.assertEqual(review.context['mode'], 'review')
        self.assertNotIn('<script>x</script>', review.content.decode())
        self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(meta),
            'proposed_json': review.context['proposed_json'],
        })
        stored = stored_metadata(self.project)
        self.assertEqual(stored['custom'], {'a': 1})
        self.assertEqual(stored['title'], 'Edited title')


class RowMarkupTest(TestCase):
    def setUp(self):
        ensure_family('default')
        milestones = [
            {'name': 'M1', 'date': '2026-03-01'},
            {'name': 'M2', 'date': '2026-06-01'},
        ]
        self.project = make_entity(meta=valid_project_meta(milestones=milestones))
        self.editor = User.objects.create_user(username='ed', password='pass', email='ed@x.com')
        bind(self.editor, self.project, 'Editor', 3)
        self.client.force_login(self.editor)

    def test_get_contains_row_template_and_script(self):
        response = self.client.get(reverse('project_update', args=[self.project.pk]))
        body = response.content.decode()
        template = re.search(
            r'<template data-row-template="milestones">(.*?)</template>', body, re.S
        )
        self.assertIsNotNone(template)
        self.assertIn('milestones.__INDEX__.name', template.group(1))
        self.assertIn('data-add-row="milestones"', body)
        fieldset = re.search(
            r'<fieldset[^>]*data-rows="milestones">(.*?)</fieldset>', body, re.S
        ).group(1)
        existing = fieldset.replace(template.group(0), '')
        self.assertEqual(existing.count('data-remove-row'), 2)
        self.assertIn('data-remove-row', template.group(1))
        self.assertRegex(body, r'<script[^>]+src="[^"]*js/entity-update\.js"')
