from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.urls import reverse as _reverse

from pipes.access.models import AccessRole
from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity, EntityVersion
from pipes.family.models import Family, FamilyKind


class ConfigRecordNoteDisplayTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u', password='pass')
        self.client.force_login(self.user)
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )

    def test_note_banner_shown_when_note_set(self):
        config = ConfigRecord.objects.create(
            name='cfg', data='', format='TOML',
            status=ConfigRecord.Status.SUBMITTED,
            note="Project 'myproj' and all related entities deleted on 2026-06-11",
            created_by=self.user, updated_by=self.user,
        )
        url = reverse('myproject_config_record_update', kwargs={'pk': config.pk})
        response = self.client.get(url)
        self.assertContains(response, 'Project deleted:')
        self.assertContains(response, 'myproj')

    def test_note_banner_hidden_when_no_note(self):
        config = ConfigRecord.objects.create(
            name='cfg2', data='', format='TOML',
            status=ConfigRecord.Status.SUBMITTED,
            created_by=self.user, updated_by=self.user,
        )
        url = reverse('myproject_config_record_update', kwargs={'pk': config.pk})
        response = self.client.get(url)
        self.assertNotContains(response, 'Project deleted:')


class ConfigRecordCreateViewTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='creator', password='pass')
        self.client.force_login(self.user)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.url = _reverse('myproject_config_record_create')

    def test_get_renders_create_form(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b'Save &amp; Validate', response.content)

    def test_post_creates_record_and_redirects_to_update(self):
        response = self.client.post(self.url, {
            'name': 'my-config',
            'format': 'TOML',
            'content': '',
        })
        self.assertEqual(response.status_code, 302)
        record = ConfigRecord.objects.get(name='my-config')
        self.assertIn(str(record.pk), response['Location'])

    def test_post_missing_name_rerenders_form(self):
        response = self.client.post(self.url, {'name': '', 'format': 'TOML', 'content': ''})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Name is required')

    def test_post_invalid_format_rerenders_form(self):
        response = self.client.post(self.url, {'name': 'cfg', 'format': 'XML', 'content': ''})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Format must be one of')


class ConfigRecordCreateViewContextTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='ctx_user', password='pass')
        self.client.force_login(self.user)
        self.family, _ = Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        FamilyKind.objects.get_or_create(
            family=self.family, kind='project_run',
            defaults={'label': 'Project Run', 'label_plural': 'Project Runs'},
        )
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        self.project = Entity.objects.create(
            family='default', kind='project', name='test_proj', created_by=self.user,
        )
        EntityVersion.objects.create(
            entity=self.project, version=1, is_current=True,
            metadata={'name': 'Test Project', 'title': 'Test Project',
                      'scheduled_start': '2025-01-01', 'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}},
        )
        from pipes.access.models import UserResourceBinding
        from pipes.access.models import AccessRole as AR
        role = AR.objects.get(name='Admin')
        from django.contrib.contenttypes.models import ContentType
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=role,
        )
        self.url = reverse('myproject_config_record_create')

    def test_get_with_anchor_and_kind_shows_context_banner(self):
        response = self.client.get(self.url, {'anchor': self.project.pk, 'kind': 'project_run'})
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Test Project', response.content)

    def test_get_with_invalid_anchor_falls_back_to_generic(self):
        response = self.client.get(self.url, {'anchor': 99999, 'kind': 'project_run'})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context.get('anchor_entity'))

    def test_get_with_invalid_kind_falls_back_to_generic(self):
        response = self.client.get(self.url, {'anchor': self.project.pk, 'kind': 'nonsense'})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context.get('anchor_entity'))

    def test_post_with_context_stores_context_kind_in_redirect(self):
        response = self.client.post(self.url, {
            'name': 'ctx-cfg',
            'format': 'TOML',
            'content': '',
            'anchor_pk': self.project.pk,
            'context_kind': 'project_run',
        })
        self.assertEqual(response.status_code, 302)
        self.assertIn('kind=project_run', response['Location'])
