import html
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
from pipes.domain.helpers.entity_form import build_entity_form_fields, read_entity_form_submission
from pipes.domain.helpers.entity_update import metadata_fingerprint
from pipes.domain.tests.form_helpers import post_from_fields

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
        # The project is In Progress once a model of a run has a model run; date rules fire only then.
        model = make_entity(kind='model', meta={'name': 'M'})
        model_run = make_entity(kind='model_run', meta={'name': 'MR'})
        EntityRelationship.objects.create(source=run, target=model, label='requires')
        EntityRelationship.objects.create(source=model, target=model_run, label='performs')
        response = self.review_response(scheduled_end='2026-06-01')
        self.assertEqual(response.context['mode'], 'review')
        impacts = response.context['plan']['impacts']
        # The run's date warning, then the project's own Structural row (In Progress: warning).
        self.assertEqual([i['entity_id'] for i in impacts], [run.pk, self.project.pk])
        self.assertEqual({i['impact'] for i in impacts}, {'warning'})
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

    def test_apply_records_updated_by_on_the_version(self):
        review = self.review_response(description='New text')
        self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': review.context['proposed_json'],
        })
        version = EntityVersion.objects.get(entity=self.project, is_current=True)
        self.assertEqual(version.updated_by, self.editor)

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
        with mock.patch('pipes.domain.helpers.entity_update.ImpactAnalyzer') as analyzer:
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


REQUIREMENTS = [
    {'name': 'x', 'value': 'a'},
    {'name': 'y', 'value': 'b'},
    {'name': 'z', 'value': 7},
]


def hidden_value(response, name):
    """The decoded value of a hidden input, as a browser would submit it."""
    body = response.content.decode()
    match = re.search(rf'<input type="hidden" name="{name}" value="([^"]*)"', body)
    assert match, f'no hidden input {name}'
    return html.unescape(match.group(1))


class ProjectUpdateRowsAndHardeningTest(TestCase):
    def setUp(self):
        ensure_family('default')
        self.meta = valid_project_meta(requirements=[dict(r) for r in REQUIREMENTS])
        self.project = make_entity(meta=self.meta)
        self.editor = User.objects.create_user(username='ed', password='pass', email='ed@x.com')
        bind(self.editor, self.project, 'Editor', 3)
        self.url = reverse('project_update', args=[self.project.pk])
        self.client.force_login(self.editor)

    def review_post(self, meta, extra=None, drop_prefixes=(), base_json=None):
        data = post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        for key in [k for k in data if k.startswith(tuple(drop_prefixes))]:
            del data[key]
        data.update(fingerprint=metadata_fingerprint(self.meta), action='review')
        if base_json is not None:
            data['base_json'] = base_json
        data.update(extra or {})
        return data

    # -- rows: positional matching -----------------------------------------

    def test_rows_container_starts_next_index_past_the_last_row(self):
        response = self.client.get(self.url)
        body = response.content.decode()
        self.assertIn('data-rows-container="requirements" data-next-index="3"', body)
        self.assertIn('data-rows-container="milestones" data-next-index="0"', body)
        # the blank template row's nested containers also start at zero
        self.assertNotIn('data-next-index="1"', body)

    def test_remove_last_then_add_does_not_inherit_the_removed_rows_value(self):
        # z (index 2, value 7) removed; the page hands the new row index 3.
        data = self.review_post(self.meta, drop_prefixes=('requirements.2.',), extra={
            'requirements.3.name': 'w', 'requirements.3.value': 'typed',
        })
        review = self.client.post(self.url, data)
        self.assertEqual(review.context['mode'], 'review')
        proposed = json.loads(review.context['proposed_json'])
        self.assertEqual(
            proposed['requirements'],
            [{'name': 'x', 'value': 'a'}, {'name': 'y', 'value': 'b'},
             {'name': 'w', 'value': 'typed'}],
        )

    def test_remove_middle_back_to_edit_resubmit_keeps_later_rows_data(self):
        form = self.client.get(self.url)
        data = self.review_post(
            self.meta, drop_prefixes=('requirements.1.',), base_json=form.context['base_json']
        )
        review = self.client.post(self.url, data)
        first = json.loads(review.context['proposed_json'])
        self.assertEqual(
            first['requirements'], [{'name': 'x', 'value': 'a'}, {'name': 'z', 'value': 7}]
        )

        back = self.client.post(self.url, {
            'action': 'edit',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': review.context['proposed_json'],
        })
        self.assertEqual(back.context['mode'], 'edit')
        self.assertIn('data-rows-container="requirements" data-next-index="2"', back.content.decode())
        self.assertEqual(json.loads(hidden_value(back, 'base_json')), first)

        resubmit = post_from_fields(back.context['fields'])
        resubmit.update(
            fingerprint=metadata_fingerprint(self.meta), action='review',
            base_json=hidden_value(back, 'base_json'),
        )
        again = self.client.post(self.url, resubmit)
        self.assertEqual(again.context['mode'], 'review')
        self.assertEqual(json.loads(again.context['proposed_json']), first)

    def test_invalid_or_missing_base_json_falls_back_to_current_metadata(self):
        for base in ('{not json', '[1, 2]', '{"requirements": NaN}', None):
            data = self.review_post(self.meta, extra={'description': 'Edited'}, base_json=base)
            review = self.client.post(self.url, data)
            self.assertEqual(review.context['mode'], 'review', base)
            proposed = json.loads(review.context['proposed_json'])
            self.assertEqual(proposed['requirements'], REQUIREMENTS, base)

    # -- validation hardening ----------------------------------------------

    def test_name_longer_than_255_is_reported_and_nothing_is_written(self):
        review = self.client.post(self.url, self.review_post(self.meta, extra={'name': 'x' * 256}))
        self.assertEqual(review.status_code, 200)
        self.assertEqual(review.context['mode'], 'edit')
        self.assertTrue(any('255' in e for e in review.context['errors']))
        applied = self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': json.dumps(dict(self.meta, name='x' * 256)),
        })
        self.assertEqual(applied.status_code, 200)
        self.assertEqual(applied.context['mode'], 'edit')
        self.assertTrue(applied.context['errors'])
        self.assertEqual(stored_metadata(self.project), self.meta)

    def test_non_finite_json_constants_are_treated_as_bad_json(self):
        for text in ('{"name": NaN}', '{"name": "P", "x": Infinity}'):
            response = self.client.post(self.url, {
                'action': 'apply',
                'fingerprint': metadata_fingerprint(self.meta),
                'proposed_json': text,
            })
            self.assertEqual(response.status_code, 200, text)
            self.assertEqual(response.context['mode'], 'edit', text)
            self.assertTrue(response.context['errors'], text)
        self.assertEqual(stored_metadata(self.project), self.meta)

    def test_stale_message_renders_with_the_danger_tag(self):
        response = self.client.post(self.url, {'action': 'review', 'fingerprint': 'stale'})
        tags = [m.tags for m in get_messages(response.wsgi_request)]
        self.assertEqual(len(tags), 1)
        self.assertIn('danger', tags[0].split())

    def test_add_and_remove_buttons_have_accessible_names(self):
        body = self.client.get(self.url).content.decode()
        self.assertIn('aria-label="Add milestones row"', body)
        self.assertIn('aria-label="Remove milestones row"', body)
        self.assertIn('aria-label="Remove requirements row"', body)

    # -- review-mode markup ------------------------------------------------

    def test_review_markup_has_centered_apply_modal_and_hidden_proposal(self):
        review = self.client.post(self.url, self.review_post(self.meta, extra={'description': 'New'}))
        body = review.content.decode()
        self.assertIn('modal-dialog-centered', body)
        self.assertIn('name="proposed_json"', body)
        self.assertNotIn('id="id_description"', body)
        self.assertNotIn('disabled', re.search(r'<button[^>]*value="apply"[^>]*>', body).group(0))

    def test_review_disables_apply_when_it_cannot_be_applied(self):
        plan = ImpactPlan(entity=self.project, change_summary=[], impacts=[], can_apply=False)
        with mock.patch('pipes.domain.helpers.entity_update.ImpactAnalyzer') as analyzer:
            analyzer.return_value.analyze.return_value = plan
            apply = self.client.post(self.url, {
                'action': 'apply',
                'fingerprint': metadata_fingerprint(self.meta),
                'proposed_json': json.dumps(dict(self.meta, description='New')),
            })
        body = apply.content.decode()
        self.assertEqual(apply.context['mode'], 'review')
        self.assertIn('modal-dialog-centered', body)
        self.assertIn('disabled', re.search(r'<button[^>]*value="apply"[^>]*>', body).group(0))
        self.assertIn('disabled', re.search(r'<button[^>]*data-bs-target="#applyUpdateModal"[^>]*>', body).group(0))

    def test_proposed_json_survives_the_hidden_input_round_trip(self):
        description = 'He said "hi" <b>& \'bye\' </b>'
        review = self.client.post(
            self.url, self.review_post(self.meta, extra={'description': description})
        )
        self.assertEqual(review.context['mode'], 'review')
        raw = hidden_value(review, 'proposed_json')
        self.assertNotIn('<b>', review.content.decode())
        proposed = json.loads(raw)
        self.assertEqual(proposed, json.loads(review.context['proposed_json']))
        self.assertEqual(proposed['description'], description)

        response = self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': hidden_value(review, 'fingerprint'),
            'proposed_json': raw,
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(stored_metadata(self.project), proposed)


class ProjectUpdateJsonValueTest(TestCase):
    def setUp(self):
        ensure_family('default')
        self.meta = valid_project_meta(
            requirements=[{'name': 'model_years', 'value': [2025, 2030, 2035, 2040]}]
        )
        self.project = make_entity(meta=self.meta)
        self.editor = User.objects.create_user(username='ed2', password='pass', email='ed2@x.com')
        bind(self.editor, self.project, 'Editor', 3)
        self.url = reverse('project_update', args=[self.project.pk])
        self.client.force_login(self.editor)

    def review(self, value, meta=None):
        meta = self.meta if meta is None else meta
        data = post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        data['fingerprint'] = metadata_fingerprint(meta)
        data['action'] = 'review'
        if value is not None:
            data['requirements.0.value'] = value
        return self.client.post(self.url, data)

    def test_get_renders_the_list_value_as_an_editable_input(self):
        body = self.client.get(self.url).content.decode()
        self.assertRegex(
            body,
            r'<input[^>]*name="requirements\.0\.value"[^>]*value="\[2025, 2030, 2035, 2040\]"',
        )

    def test_string_elements_are_escaped_and_round_trip(self):
        meta = valid_project_meta(requirements=[{'name': 'tags', 'value': ['a', 'b']}])
        EntityVersion.objects.filter(entity=self.project).update(metadata=meta)
        body = self.client.get(self.url).content.decode()
        self.assertIn('value="[&quot;a&quot;, &quot;b&quot;]"', body)
        fields = build_entity_form_fields(meta, ProjectSchema)
        result = read_entity_form_submission(meta, ProjectSchema, post_from_fields(fields))
        self.assertEqual(result, meta)

    def test_untouched_review_reports_no_changes(self):
        response = self.review(None)
        self.assertEqual(response.context['mode'], 'edit')
        self.assertIn('No changes to apply.', message_texts(response))

    def test_edited_list_is_summarised_and_applied(self):
        response = self.review('[2025, 2030]')
        self.assertEqual(response.context['mode'], 'review')
        summary = response.context['plan']['change_summary']
        self.assertTrue(summary)
        self.assertIn('2030', json.dumps(summary))
        self.client.post(self.url, {
            'action': 'apply',
            'fingerprint': metadata_fingerprint(self.meta),
            'proposed_json': response.context['proposed_json'],
        })
        self.assertEqual(stored_metadata(self.project)['requirements'][0]['value'], [2025, 2030])
