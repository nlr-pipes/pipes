"""Embedded (?embed=1) update pages: chrome-free shell, same-origin framing, done message."""

from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.contrib.staticfiles import finders
from django.core.management import call_command
from django.http import Http404
from django.test import RequestFactory, TestCase
from django.urls import reverse

from pipes.domain.helpers.entity_form import build_entity_form_fields
from pipes.domain.helpers.entity_update import metadata_fingerprint
from pipes.domain.impact import ImpactPlan
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.domain.tests.form_helpers import post_from_fields
from pipes.domain.views.EntityUpdateBaseView import EntityUpdateBaseView
from pipes.family.contrib.default.schemas.project import ProjectSchema
from pipes.family.contrib.default.schemas.project_run import ProjectRunSchema
from pipes.project.tests.test_project_run_update_view import valid_run_meta
from pipes.project.tests.test_project_update_view import (
    bind,
    make_entity,
    stored_metadata,
    valid_project_meta,
)

User = get_user_model()

EMBED_INPUT = '<input type="hidden" name="embed" value="1">'
CHROME_MARKERS = ('assistant-fab', 'breadcrumb', 'left-sidebar')


class EmbedTestBase(TestCase):
    """Runs every test once per kind (project, project_run)."""

    kinds = ('project', 'project_run')

    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.editor = User.objects.create_user(username='ed', password='pass', email='ed@x.com')

    def target(self, kind):
        """(url, entity, meta, schema_class) for ``kind``; the editor is bound to the project."""
        project = make_entity(meta=valid_project_meta())
        bind(self.editor, project, 'Editor', 3)
        if kind == 'project':
            return (
                reverse('project_update', args=[project.pk]),
                project, project.current_version.metadata, ProjectSchema,
            )
        meta = valid_run_meta()
        run = make_entity(kind='project_run', meta=meta)
        EntityRelationship.objects.create(source=project, target=run, label='runs')
        return (
            reverse('project_run_update', args=[project.pk, run.pk]),
            run, meta, ProjectRunSchema,
        )

    def each_kind(self):
        for kind in self.kinds:
            with self.subTest(kind=kind):
                self.client.force_login(self.editor)
                yield (kind, *self.target(kind))

    @staticmethod
    def review_data(meta, schema_class, **overrides):
        data = post_from_fields(build_entity_form_fields(meta, schema_class))
        data.update(fingerprint=metadata_fingerprint(meta), action='review', embed='1')
        data.update(overrides)
        return data

    def assertNoChrome(self, response):
        body = response.content.decode()
        for marker in CHROME_MARKERS:
            self.assertNotIn(marker, body, marker)

    def assertEmbedFrame(self, response):
        self.assertEqual(response['X-Frame-Options'], 'SAMEORIGIN')


class EmbedGetTest(EmbedTestBase):
    def test_non_embed_get_keeps_the_chrome_and_denies_framing(self):
        for kind, url, entity, meta, schema in self.each_kind():
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['X-Frame-Options'], 'DENY')
            body = response.content.decode()
            self.assertIn('assistant-fab', body)
            self.assertNotIn('data-embed-cancel', body)
            self.assertNotIn(EMBED_INPUT, body)
            self.assertNotIn('<details', body)
            self.assertNotIn('position: sticky', body)

    def test_embed_get_is_a_chrome_free_framable_page(self):
        for kind, url, entity, meta, schema in self.each_kind():
            response = self.client.get(url + '?embed=1')
            self.assertEqual(response.status_code, 200)
            self.assertEmbedFrame(response)
            self.assertNoChrome(response)
            body = response.content.decode()
            self.assertIn('data-embed-cancel', body)
            self.assertIn('entity-update-embed.js', body)
            self.assertIn('entity-update.js', body)
            self.assertIn('<details', body)
            self.assertIn(EMBED_INPUT, body)
            self.assertIn('position: sticky', body)
            self.assertTrue(response.context['embed'])

    def test_embed_page_loads_the_stylesheet_with_the_square_corner_rule(self):
        with open(finders.find('css/base.css')) as stylesheet:
            self.assertIn('border-radius: 0 !important', stylesheet.read())
        for kind, url, entity, meta, schema in self.each_kind():
            body = self.client.get(url + '?embed=1').content.decode()
            self.assertRegex(body, r'<link[^>]*href="[^"]*/css/base\.css[^"]*"')

    def test_embed_get_does_not_print_a_group_label_twice(self):
        for kind, url, entity, meta, schema in self.each_kind():
            body = self.client.get(url + '?embed=1').content.decode()
            label = next(
                f.label for f in build_entity_form_fields(meta, schema)
                if f.widget in ('group', 'rows') and not f.required
            )
            self.assertEqual(body.count(f'>{label}</summary>'), 1)
            self.assertNotIn(f'>{label}</legend>', body)

    def test_embed_page_shows_the_flash_messages(self):
        for kind, url, entity, meta, schema in self.each_kind():
            data = self.review_data(meta, schema)  # untouched -> "No changes to apply."
            response = self.client.post(url, data)
            self.assertContains(response, 'No changes to apply.')

    def test_unknown_embed_value_is_not_embed(self):
        for kind, url, entity, meta, schema in self.each_kind():
            response = self.client.get(url + '?embed=0')
            self.assertEqual(response['X-Frame-Options'], 'DENY')
            self.assertContains(response, 'assistant-fab')


class EmbedFlowTest(EmbedTestBase):
    def test_review_keeps_embed_and_both_forms_carry_it(self):
        for kind, url, entity, meta, schema in self.each_kind():
            response = self.client.post(url, self.review_data(meta, schema, description='Edited'))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.context['mode'], 'review')
            self.assertEmbedFrame(response)
            self.assertNoChrome(response)
            body = response.content.decode()
            self.assertEqual(body.count(EMBED_INPUT), 2)  # Back to edit + Apply
            self.assertIn('position: sticky', body)
            self.assertIn('applyUpdateModal', body)
            self.assertIn('data-embed-cancel', body)

    def test_non_embed_review_has_no_embed_cancel(self):
        for kind, url, entity, meta, schema in self.each_kind():
            data = self.review_data(meta, schema, description='Edited', embed='0')
            response = self.client.post(url, data)
            self.assertEqual(response.context['mode'], 'review')
            self.assertNotContains(response, 'data-embed-cancel')

    def test_validation_error_rerender_stays_embed(self):
        for kind, url, entity, meta, schema in self.each_kind():
            response = self.client.post(url, self.review_data(meta, schema, name=''))
            self.assertEqual(response.context['mode'], 'edit')
            self.assertTrue(response.context['errors'])
            self.assertEmbedFrame(response)
            self.assertNoChrome(response)
            self.assertIn(EMBED_INPUT, response.content.decode())

    def test_back_to_edit_stays_embed(self):
        for kind, url, entity, meta, schema in self.each_kind():
            review = self.client.post(url, self.review_data(meta, schema, description='Edited'))
            response = self.client.post(url, {
                'action': 'edit',
                'embed': '1',
                'fingerprint': metadata_fingerprint(meta),
                'proposed_json': review.context['proposed_json'],
            })
            self.assertEqual(response.context['mode'], 'edit')
            self.assertEmbedFrame(response)
            self.assertNoChrome(response)
            self.assertIn(EMBED_INPUT, response.content.decode())

    def test_conflict_refusal_stays_embed(self):
        for kind, url, entity, meta, schema in self.each_kind():
            review = self.client.post(url, self.review_data(meta, schema, description='Edited'))
            plan = ImpactPlan(entity=entity, change_summary=[], impacts=[], can_apply=False)
            with mock.patch('pipes.domain.helpers.entity_update.ImpactAnalyzer') as analyzer:
                analyzer.return_value.analyze.return_value = plan
                response = self.client.post(url, {
                    'action': 'apply',
                    'embed': '1',
                    'fingerprint': metadata_fingerprint(meta),
                    'proposed_json': review.context['proposed_json'],
                })
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.context['mode'], 'review')
            self.assertFalse(response.context['can_apply'])
            self.assertEmbedFrame(response)
            self.assertNoChrome(response)
            self.assertEqual(stored_metadata(entity), meta)

    def test_stale_fingerprint_redirects_to_the_embed_page_with_the_message(self):
        for kind, url, entity, meta, schema in self.each_kind():
            data = self.review_data(meta, schema, description='Edited')
            EntityVersion.objects.filter(entity=entity).update(
                metadata=dict(meta, description='Changed elsewhere')
            )
            response = self.client.post(url, data)
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response['Location'], url + '?embed=1')
            self.assertEmbedFrame(response)
            followed = self.client.get(response['Location'])
            self.assertEqual(followed.status_code, 200)
            self.assertNoChrome(followed)
            self.assertContains(followed, 'changed since you opened it')

    def test_non_embed_stale_fingerprint_still_redirects_to_the_plain_url(self):
        for kind, url, entity, meta, schema in self.each_kind():
            data = self.review_data(meta, schema, description='Edited')
            del data['embed']
            EntityVersion.objects.filter(entity=entity).update(
                metadata=dict(meta, description='Changed elsewhere')
            )
            response = self.client.post(url, data)
            self.assertEqual(response['Location'], url)
            self.assertEqual(response['X-Frame-Options'], 'DENY')


class EmbedApplyTest(EmbedTestBase):
    def apply(self, url, entity, meta, schema, **extra):
        review = self.client.post(url, self.review_data(meta, schema, **extra))
        self.assertEqual(review.context['mode'], 'review')
        return self.client.post(url, {
            'action': 'apply',
            'embed': '1',
            'fingerprint': metadata_fingerprint(meta),
            'proposed_json': review.context['proposed_json'],
        })

    def test_apply_renders_the_done_page_without_redirect_or_flash(self):
        for kind, url, entity, meta, schema in self.each_kind():
            response = self.apply(url, entity, meta, schema, description='Saved text')
            self.assertEqual(response.status_code, 200)
            self.assertTemplateUsed(response, 'entity-update-done.html')
            self.assertEmbedFrame(response)
            body = response.content.decode()
            self.assertIn('pipes-entity-update', body)
            self.assertIn('applied', body)
            self.assertIn('Saved text', body)
            self.assertNoChrome(response)
            self.assertEqual(response.context['entity_pk'], entity.pk)
            self.assertEqual(stored_metadata(entity)['description'], 'Saved text')
            version = EntityVersion.objects.get(entity=entity, is_current=True)
            self.assertEqual(version.updated_by, self.editor)
            self.assertEqual([str(m) for m in get_messages(response.wsgi_request)], [])

    def test_metadata_cannot_break_out_of_the_script_element(self):
        for kind, url, entity, meta, schema in self.each_kind():
            nasty = 'x</script><b>boom</b>'
            response = self.apply(url, entity, meta, schema, description=nasty)
            self.assertEqual(response.status_code, 200)
            body = response.content.decode()
            self.assertNotIn('</script><b>', body)
            self.assertNotIn('<b>boom', body)
            self.assertEqual(stored_metadata(entity)['description'], nasty)

    def test_done_page_metadata_is_the_stored_metadata(self):
        for kind, url, entity, meta, schema in self.each_kind():
            response = self.apply(url, entity, meta, schema, description='Stored')
            self.assertEqual(response.context['metadata'], stored_metadata(entity))

    def test_apply_without_embed_still_redirects(self):
        for kind, url, entity, meta, schema in self.each_kind():
            review = self.client.post(
                url, self.review_data(meta, schema, description='Edited', embed='0')
            )
            response = self.client.post(url, {
                'action': 'apply',
                'fingerprint': metadata_fingerprint(meta),
                'proposed_json': review.context['proposed_json'],
            })
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response['X-Frame-Options'], 'DENY')
            self.assertEqual(
                [str(m) for m in get_messages(response.wsgi_request)][0].endswith('updated.'), True
            )


class EmbedPermissionTest(EmbedTestBase):
    def test_viewer_gets_403(self):
        for kind in self.kinds:
            with self.subTest(kind=kind):
                url, entity, meta, schema = self.target(kind)
                viewer = User.objects.create_user(username=f'v_{kind}', password='pass')
                bind(viewer, Entity.objects.filter(kind='project').latest('pk'), 'Viewer', 1)
                self.client.force_login(viewer)
                self.assertEqual(self.client.get(url + '?embed=1').status_code, 403)
                self.assertEqual(self.client.post(url, {'embed': '1'}).status_code, 403)

    def test_anonymous_is_sent_to_login(self):
        for kind in self.kinds:
            with self.subTest(kind=kind):
                url, entity, meta, schema = self.target(kind)
                self.client.logout()
                response = self.client.get(url + '?embed=1')
                self.assertEqual(response.status_code, 302)
                self.assertIn('/login', response['Location'])


class _NoEmbedView(EntityUpdateBaseView):
    kind = 'project'
    template_name = 'entity-update.html'

    def get_success_url(self, entity):
        return '/'

    def get_cancel_url(self, entity):
        return '/'


class EmbedUnsupportedTest(EmbedTestBase):
    def test_embed_on_a_view_without_an_embed_template_is_404(self):
        project = make_entity(meta=valid_project_meta())
        bind(self.editor, project, 'Editor', 3)
        factory = RequestFactory()
        view = _NoEmbedView.as_view()
        for method in ('get', 'post'):
            request = getattr(factory, method)(f'/x/{project.pk}/?embed=1', {'embed': '1'})
            request.user = self.editor
            request.session = {}
            with self.assertRaises(Http404):
                view(request, pk=project.pk)

    def test_get_template_name(self):
        view = _NoEmbedView()
        view.embed = False
        self.assertEqual(view.get_template_name(), 'entity-update.html')
        self.assertEqual(_NoEmbedView.done_template_name, 'entity-update-done.html')
        self.assertIsNone(_NoEmbedView.embed_template_name)
