"""The pipeline pages hand the viewers the update-page URLs for the edit drawer."""

import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils.html import escapejs

from pipes.domain.models import EntityRelationship
from pipes.project.tests.test_project_run_update_view import valid_run_meta
from pipes.project.tests.test_project_update_view import bind, make_entity, valid_project_meta

User = get_user_model()

PK_PLACEHOLDER = '987654321'


class PipelineTemplateTestBase(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)
        self.project = make_entity(meta=valid_project_meta())
        self.run = make_entity(kind='project_run', meta=valid_run_meta())
        EntityRelationship.objects.create(source=self.project, target=self.run, label='runs')
        self.editor = User.objects.create_user(username='ed', password='pass', email='ed@x.com')
        bind(self.editor, self.project, 'Editor', 3)
        self.viewer = User.objects.create_user(username='vw', password='pass', email='vw@x.com')
        bind(self.viewer, self.project, 'Viewer', 1)

    def get_as(self, user, url):
        self.client.force_login(user)
        return self.client.get(url)


class ProjectPipelineTemplateTest(PipelineTemplateTestBase):
    def setUp(self):
        super().setUp()
        self.url = reverse('entity_pipeline', args=[self.project.pk])

    def test_editor_gets_update_urls_as_fifth_init_argument(self):
        response = self.get_as(self.editor, self.url)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        project_url = reverse('project_update', args=[self.project.pk])
        run_url = reverse('project_run_update', args=[self.project.pk, int(PK_PLACEHOLDER)])
        self.assertIn(f'"{project_url}"', html)
        self.assertIn(f'"{run_url}".replace("{PK_PLACEHOLDER}", "__pk__")', html)
        call = re.search(r'window\.initProjectPipelineViewer\((.*?)\);', html, re.S)
        self.assertIsNotNone(call)
        args = [a.strip() for a in call.group(1).split(',')]
        self.assertEqual(len(args), 5)
        self.assertEqual(args[3], 'projectMeta')
        self.assertEqual(args[4], 'updateUrls')

    def test_update_urls_map_has_a_team_entry_with_the_pk_placeholder(self):
        html = self.get_as(self.editor, self.url).content.decode()
        team_url = reverse('project_team_update', args=[self.project.pk, int(PK_PLACEHOLDER)])
        self.assertIn(f'team: "{team_url}".replace("{PK_PLACEHOLDER}", "__pk__")', html)
        urls = re.search(r'const updateUrls = \{(.*?)\};', html, re.S)
        self.assertIsNotNone(urls)
        self.assertEqual(
            re.findall(r'^\s*(\w+):', urls.group(1), re.M), ['project', 'project_run', 'team', 'model', 'model_run', 'dataset', 'task']
        )

    def test_update_urls_map_has_a_model_entry_with_the_pk_placeholder(self):
        html = self.get_as(self.editor, self.url).content.decode()
        model_url = reverse('project_model_update', args=[self.project.pk, int(PK_PLACEHOLDER)])
        self.assertIn(f'model: "{model_url}".replace("{PK_PLACEHOLDER}", "__pk__")', html)

    def test_update_urls_map_has_a_model_run_entry_with_the_pk_placeholder(self):
        html = self.get_as(self.editor, self.url).content.decode()
        # The template passes the URL through |escapejs, which writes the hyphen of "model-runs" as \u002D.
        model_run_url = escapejs(reverse('project_model_run_update', args=[self.project.pk, int(PK_PLACEHOLDER)]))
        self.assertIn(f'model_run: "{model_run_url}".replace("{PK_PLACEHOLDER}", "__pk__")', html)

    def test_update_urls_map_has_a_dataset_entry_with_the_pk_placeholder(self):
        html = self.get_as(self.editor, self.url).content.decode()
        dataset_url = escapejs(reverse('project_dataset_update', args=[self.project.pk, int(PK_PLACEHOLDER)]))
        self.assertIn(f'dataset: "{dataset_url}".replace("{PK_PLACEHOLDER}", "__pk__")', html)

    def test_update_urls_map_has_a_task_entry_with_the_pk_placeholder(self):
        html = self.get_as(self.editor, self.url).content.decode()
        task_url = escapejs(reverse('project_task_update', args=[self.project.pk, int(PK_PLACEHOLDER)]))
        self.assertIn(f'task: "{task_url}".replace("{PK_PLACEHOLDER}", "__pk__")', html)

    def test_entity_pk_still_defined(self):
        html = self.get_as(self.editor, self.url).content.decode()
        self.assertIn(f'projectMeta._entity_pk = {self.project.pk};', html)

    def test_viewer_still_gets_the_page(self):
        self.assertEqual(self.get_as(self.viewer, self.url).status_code, 200)


class ProjectRunDetailTemplateTest(PipelineTemplateTestBase):
    def setUp(self):
        super().setUp()
        self.url = reverse('project_run_detail', args=[self.project.pk, self.run.pk])

    def test_editor_gets_update_urls_as_fifth_init_argument(self):
        response = self.get_as(self.editor, self.url)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        run_url = reverse('project_run_update', args=[self.project.pk, self.run.pk])
        self.assertIn(f'project_run: "{run_url}"', html)
        call = re.search(r'window\.initProjectRunPipelineViewer\((.*?)\);', html, re.S)
        self.assertIsNotNone(call)
        args = [a.strip() for a in call.group(1).split(',')]
        self.assertEqual(len(args), 5)
        self.assertEqual(args[2], 'runMeta')
        self.assertEqual(args[4], 'updateUrls')

    def test_update_urls_map_has_exactly_the_run_model_and_model_run_entries(self):
        html = self.get_as(self.editor, self.url).content.decode()
        urls = re.search(r'const updateUrls = \{(.*?)\};', html, re.S)
        self.assertIsNotNone(urls)
        self.assertEqual(re.findall(r'^\s*(\w+):', urls.group(1), re.M), ['project_run', 'model', 'model_run'])
        model_url = reverse('project_model_update', args=[self.project.pk, int(PK_PLACEHOLDER)])
        self.assertIn(f'model: "{model_url}".replace("{PK_PLACEHOLDER}", "__pk__")', html)
        # The template passes the URL through |escapejs, which writes the hyphen of "model-runs" as \u002D.
        model_run_url = escapejs(reverse('project_model_run_update', args=[self.project.pk, int(PK_PLACEHOLDER)]))
        self.assertIn(f'model_run: "{model_run_url}".replace("{PK_PLACEHOLDER}", "__pk__")', html)

    def test_entity_pk_still_defined(self):
        html = self.get_as(self.editor, self.url).content.decode()
        self.assertIn(f'runMeta._entity_pk = {self.run.pk};', html)

    def test_viewer_still_gets_the_page(self):
        self.assertEqual(self.get_as(self.viewer, self.url).status_code, 200)


class RunHeaderRefreshTest(PipelineTemplateTestBase):
    """The server-rendered run header and delete confirmation are refreshed after an applied update."""

    def setUp(self):
        super().setUp()
        self.url = reverse('project_run_detail', args=[self.project.pk, self.run.pk])
        self.admin = User.objects.create_user(username='ad', password='pass', email='ad@x.com')
        bind(self.admin, self.project, 'Admin', 5)

    def test_title_name_description_and_delete_name_have_ids(self):
        html = self.get_as(self.admin, self.url).content.decode()
        self.assertIn('id="run-title-name"', html)
        self.assertIn('id="run-title-description"', html)
        self.assertIn('id="run-delete-name"', html)

    def test_listener_for_the_update_event_is_present_for_this_run(self):
        html = self.get_as(self.editor, self.url).content.decode()
        self.assertIn("window.addEventListener('pipes:entity-updated'", html)
        self.assertIn(f"'{self.run.pk}'", html)
        self.assertIn('.textContent', html)
        self.assertNotIn('innerHTML', html.split("'pipes:entity-updated'")[1].split('initProjectRunPipelineViewer')[0])

    def test_empty_description_paragraph_is_rendered_hidden(self):
        meta = valid_run_meta(description='')
        version = self.run.versions.get(is_current=True)
        version.metadata = meta
        version.save()
        html = self.get_as(self.editor, self.url).content.decode()
        self.assertRegex(html, r'<p [^>]*id="run-title-description"[^>]* hidden>')

    def test_description_paragraph_is_visible_when_set(self):
        html = self.get_as(self.editor, self.url).content.decode()
        self.assertNotRegex(html, r'<p [^>]*id="run-title-description"[^>]* hidden>')
