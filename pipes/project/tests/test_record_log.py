from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity, EntityVersion
from pipes.project.helpers.record_log import build_project_record_log


class BuildProjectRecordLogTest(TestCase):
    def setUp(self):
        self.creator = User.objects.create_user(
            username='creator', password='pass', email='c@x.com',
            first_name='Carol', last_name='Creator',
        )
        self.viewer = User.objects.create_user(username='viewer', password='pass', email='v@x.com')
        self.entity = Entity.objects.create(
            family='default', kind='project', name='P', created_by=self.creator
        )
        self.version = EntityVersion.objects.create(
            entity=self.entity, version=1, is_current=True, metadata={'name': 'P'},
        )

    def _cfg(self, name='cfg', context_kind=None, created_by=None, **kw):
        return ConfigRecord.objects.create(
            family='default', name=name, format='TOML', data='x=1',
            context_kind=context_kind, created_by=created_by, anchor=self.entity, **kw,
        )

    def _grant(self, user, obj, name='Viewer', level=1):
        role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
        UserResourceBinding.objects.create(
            user=user, content_type=ContentType.objects.get_for_model(obj),
            object_id=obj.pk, role=role,
        )

    def _build(self, configs=(), user=None):
        entity = Entity.objects.get(pk=self.entity.pk)
        return build_project_record_log(entity, list(configs), user or self.creator)

    def test_created_and_updated_present_without_sources(self):
        log = self._build()
        self.assertNotIn('ingested', log)
        self.assertEqual(log['created']['actor'], 'Carol Creator')
        self.assertEqual(log['created']['timestamp'], self.entity.created_at)
        self.assertIn('updated', log)

    def test_updated_absent_without_current_version(self):
        EntityVersion.objects.filter(pk=self.version.pk).update(is_current=False)
        log = self._build()
        self.assertNotIn('updated', log)
        self.assertIn('created', log)

    def test_actor_falls_back_to_email_then_none(self):
        no_name = User.objects.create_user(username='nn', password='pass', email='nn@x.com')
        Entity.objects.filter(pk=self.entity.pk).update(created_by=no_name)
        self.assertEqual(self._build()['created']['actor'], 'nn@x.com')
        Entity.objects.filter(pk=self.entity.pk).update(created_by=None)
        self.assertIsNone(self._build()['created']['actor'])

    def test_updated_actor_from_version_updated_by(self):
        self.assertIsNone(self._build()['updated']['actor'])
        EntityVersion.objects.filter(pk=self.version.pk).update(updated_by=self.creator)
        log = self._build()
        self.assertEqual(log['updated']['actor'], 'Carol Creator')

    def test_ingested_entry_shape(self):
        cfg = self._cfg(created_by=self.creator, status='SUBMITTED')
        entry = self._build([cfg])['ingested'][0]
        self.assertEqual(entry['name'], 'cfg')
        self.assertEqual(entry['format'], 'TOML')
        self.assertEqual(entry['status'], 'SUBMITTED')
        self.assertEqual(entry['actor'], 'Carol Creator')
        self.assertEqual(entry['timestamp'], cfg.created_at)

    def test_ingested_keeps_order_given(self):
        a, b = self._cfg('a'), self._cfg('b')
        names = [e['name'] for e in self._build([b, a])['ingested']]
        self.assertEqual(names, ['b', 'a'])

    def test_name_url_for_superuser(self):
        cfg = self._cfg()
        root = User.objects.create_superuser(username='root', password='pass', email='r@x.com')
        entry = self._build([cfg], user=root)['ingested'][0]
        self.assertEqual(entry['name_url'], reverse('myproject_config_record_update', kwargs={'pk': cfg.pk}))

    def test_name_url_for_user_with_role_on_config(self):
        cfg = self._cfg()
        self._grant(self.viewer, cfg)
        entry = self._build([cfg], user=self.viewer)['ingested'][0]
        self.assertIsNotNone(entry['name_url'])

    def test_name_url_none_without_role(self):
        cfg = self._cfg()
        self._grant(self.viewer, self.entity)  # role on the project does not reach the config
        entry = self._build([cfg], user=self.viewer)['ingested'][0]
        self.assertIsNone(entry['name_url'])

    def test_kind_suffix_only_with_context_kind(self):
        root = User.objects.create_superuser(username='root', password='pass', email='r@x.com')
        plain = self._cfg('plain')
        kinded = self._cfg('kinded', context_kind='project_run')
        entries = {e['name']: e for e in self._build([plain, kinded], user=root)['ingested']}
        self.assertNotIn('?kind=', entries['plain']['name_url'])
        self.assertTrue(entries['kinded']['name_url'].endswith('?kind=project_run'))
