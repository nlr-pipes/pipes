from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from pipes.config.models import ConfigRecord
from pipes.family.models import Family


class ConfigRecordNoteDisplayTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u', password='pass')
        self.client.force_login(self.user)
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
        url = reverse('myspace_config_record_create') + f'?id={config.pk}'
        response = self.client.get(url)
        self.assertContains(response, 'Project deleted:')
        self.assertContains(response, 'myproj')

    def test_note_banner_hidden_when_no_note(self):
        config = ConfigRecord.objects.create(
            name='cfg2', data='', format='TOML',
            status=ConfigRecord.Status.SUBMITTED,
            created_by=self.user, updated_by=self.user,
        )
        url = reverse('myspace_config_record_create') + f'?id={config.pk}'
        response = self.client.get(url)
        self.assertNotContains(response, 'Project deleted:')
