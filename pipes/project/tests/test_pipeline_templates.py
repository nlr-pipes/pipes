"""The pipeline pages hand the viewers the update-page URLs for the edit drawer."""

import re

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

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

    def test_entity_pk_still_defined(self):
        html = self.get_as(self.editor, self.url).content.decode()
        self.assertIn(f'runMeta._entity_pk = {self.run.pk};', html)

    def test_viewer_still_gets_the_page(self):
        self.assertEqual(self.get_as(self.viewer, self.url).status_code, 200)
