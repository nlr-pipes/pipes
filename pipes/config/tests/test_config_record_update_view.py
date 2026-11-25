import os

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole
from pipes.config.models import ConfigRecord
from pipes.family.models import Family


TOML_FIXTURE = open(
    os.path.join(os.path.dirname(__file__), 'data', 'test-project.toml')
).read()

PROJECT_RUN_TOML = """
[[project_runs]]
name = "run_append"
description = "Appended run"
scheduled_start = "2025-03-01"
scheduled_end = "2025-06-30"
"""


class ConfigRecordUpdateViewGetTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u', password='pass')
        self.client.force_login(self.user)
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.record = ConfigRecord.objects.create(
            name='test-cfg', data='', format='TOML',
            family='default', status=ConfigRecord.Status.DRAFT,
            created_by=self.user, updated_by=self.user,
        )

    def test_url_resolves(self):
        url = reverse('myproject_config_record_update', kwargs={'pk': self.record.pk})
        self.assertIsNotNone(url)

    def test_get_returns_200(self):
        url = reverse('myproject_config_record_update', kwargs={'pk': self.record.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_get_returns_404_for_missing_record(self):
        url = reverse('myproject_config_record_update', kwargs={'pk': 99999})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_unauthenticated_redirects(self):
        self.client.logout()
        url = reverse('myproject_config_record_update', kwargs={'pk': self.record.pk})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response['Location'])


class ConfigRecordUpdateViewPostTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='u2', password='pass')
        self.client.force_login(self.user)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        from pipes.access.models import AccessRole
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        self.record = ConfigRecord.objects.create(
            name='upd-cfg', data='', format='TOML',
            family='default', status=ConfigRecord.Status.DRAFT,
            created_by=self.user, updated_by=self.user,
        )
        self.url = reverse('myproject_config_record_update', kwargs={'pk': self.record.pk})

    def test_save_updates_record_name(self):
        self.client.post(self.url, {
            'action': 'save', 'name': 'renamed', 'format': 'TOML', 'content': '',
        })
        self.record.refresh_from_db()
        self.assertEqual(self.record.name, 'renamed')

    def test_save_with_valid_content_sets_validated_status(self):
        self.client.post(self.url, {
            'action': 'save', 'name': 'upd-cfg', 'format': 'TOML', 'content': TOML_FIXTURE,
        })
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, ConfigRecord.Status.VALIDATED)

    def test_save_missing_name_returns_200_with_error(self):
        response = self.client.post(self.url, {
            'action': 'save', 'name': '', 'format': 'TOML', 'content': '',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Name is required')

    def test_submit_creates_project_entity_and_redirects(self):
        # First validate
        self.client.post(self.url, {
            'action': 'save', 'name': 'upd-cfg', 'format': 'TOML', 'content': TOML_FIXTURE,
        })
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, ConfigRecord.Status.VALIDATED)

        response = self.client.post(self.url, {
            'action': 'submit', 'name': 'upd-cfg', 'format': 'TOML', 'content': TOML_FIXTURE,
        })
        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, ConfigRecord.Status.SUBMITTED)
        self.assertIn('overview', response['Location'])

    def test_resubmitting_an_already_submitted_config_does_not_create_duplicate_entities(self):
        """A browser-back then re-submit (or any replayed submit POST) on an
        already-SUBMITTED record must be a no-op, not re-run ingestion."""
        self.client.post(self.url, {
            'action': 'validate', 'name': 'upd-cfg', 'format': 'TOML', 'content': TOML_FIXTURE,
        })
        self.client.post(self.url, {
            'action': 'submit', 'name': 'upd-cfg', 'format': 'TOML', 'content': TOML_FIXTURE,
        })
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, ConfigRecord.Status.SUBMITTED)
        entity_count_after_first_submit = self.record.entities.count()
        self.assertGreater(entity_count_after_first_submit, 0)

        response = self.client.post(self.url, {
            'action': 'submit', 'name': 'upd-cfg', 'format': 'TOML', 'content': TOML_FIXTURE,
        })
        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, ConfigRecord.Status.SUBMITTED)
        self.assertEqual(self.record.entities.count(), entity_count_after_first_submit)


class ConfigRecordUpdateViewContextBannerTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='banner_user', password='pass')
        self.client.force_login(self.user)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        from pipes.family.models import FamilyKind
        from pipes.family.models import Family as F
        fam = F.objects.get(name='default')
        FamilyKind.objects.get_or_create(family=fam, kind='project_run',
            defaults={'label': 'Project Run', 'label_plural': 'Project Runs'})
        from pipes.access.models import AccessRole
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        from pipes.domain.models import Entity, EntityVersion
        from pipes.access.models import UserResourceBinding
        from django.contrib.contenttypes.models import ContentType
        self.project = Entity.objects.create(
            family='default', kind='project', name='banner_proj', created_by=self.user,
        )
        EntityVersion.objects.create(
            entity=self.project, version=1, is_current=True,
            metadata={'name': 'Banner Project', 'title': 'Banner Project',
                      'scheduled_start': '2025-01-01', 'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}},
        )
        role = AccessRole.objects.get(name='Admin')
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.get_or_create(
            user=self.user, content_type=ct, object_id=self.project.pk,
            defaults={'role': role},
        )
        self.record = ConfigRecord.objects.create(
            name='banner-cfg', data='', format='TOML', family='default',
            status=ConfigRecord.Status.DRAFT, anchor=self.project,
            created_by=self.user, updated_by=self.user,
        )
        from pipes.access.models import UserResourceBinding as URB
        ct_cfg = ContentType.objects.get_for_model(ConfigRecord)
        URB.objects.get_or_create(user=self.user, content_type=ct_cfg, object_id=self.record.pk,
            defaults={'role': role})
        self.url = reverse('myproject_config_record_update', kwargs={'pk': self.record.pk})

    def test_get_with_kind_param_shows_context_banner(self):
        response = self.client.get(self.url, {'kind': 'project_run'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Banner Project')

    def test_get_without_kind_param_infers_from_anchor(self):
        # anchor=project with no context_kind → inferred context_kind='project_run', banner shown
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.context.get('anchor_entity'))
        self.assertEqual(response.context.get('context_kind'), 'project_run')


class ConfigRecordUpdateViewProjectRunSubmitTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='run_submit', password='pass')
        self.client.force_login(self.user)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        from pipes.family.models import FamilyKind
        fam = Family.objects.get(name='default')
        FamilyKind.objects.get_or_create(family=fam, kind='project_run',
            defaults={'label': 'Project Run', 'label_plural': 'Project Runs'})
        from pipes.access.models import AccessRole
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3})
        from pipes.domain.models import Entity, EntityVersion
        from pipes.access.models import UserResourceBinding
        from django.contrib.contenttypes.models import ContentType
        self.project = Entity.objects.create(
            family='default', kind='project', name='submit_proj', created_by=self.user,
        )
        EntityVersion.objects.create(
            entity=self.project, version=1, is_current=True,
            metadata={'name': 'Submit Project', 'title': 'Submit Project',
                      'scheduled_start': '2025-01-01', 'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}},
        )
        admin_role = AccessRole.objects.get(name='Admin')
        ct_entity = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.get_or_create(
            user=self.user, content_type=ct_entity, object_id=self.project.pk,
            defaults={'role': admin_role},
        )
        self.record = ConfigRecord.objects.create(
            name='run-submit-cfg', data=PROJECT_RUN_TOML, format='TOML', family='default',
            status=ConfigRecord.Status.VALIDATED, anchor=self.project,
            created_by=self.user, updated_by=self.user,
        )
        ct_cfg = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.get_or_create(
            user=self.user, content_type=ct_cfg, object_id=self.record.pk,
            defaults={'role': admin_role},
        )
        self.url = reverse('myproject_config_record_update', kwargs={'pk': self.record.pk})

    def test_submit_project_run_creates_run_entity_linked_to_project(self):
        from pipes.domain.models import Entity as E, EntityRelationship
        response = self.client.post(self.url + '?kind=project_run', {
            'action': 'submit',
            'name': 'run-submit-cfg',
            'format': 'TOML',
            'content': PROJECT_RUN_TOML,
        })
        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, ConfigRecord.Status.SUBMITTED)
        run_entity = E.objects.filter(kind='project_run', name='run_append').first()
        self.assertIsNotNone(run_entity)
        link = EntityRelationship.objects.filter(
            source=self.project, target=run_entity, label='runs',
        ).first()
        self.assertIsNotNone(link)


MODEL_RUN_TOML = """
[[model_runs]]
name = "dsgrid_baseline_2025"
description = "Baseline run for 2025."
version = "3.0.0"
"""


class ConfigRecordUpdateViewModelRunSubmitTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='mr_submit', password='pass')
        self.client.force_login(self.user)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        from pipes.family.models import FamilyKind, Family as F
        fam = F.objects.get(name='default')
        FamilyKind.objects.get_or_create(family=fam, kind='model_run',
            defaults={'label': 'Model Run', 'label_plural': 'Model Runs'})
        from pipes.access.models import AccessRole
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        from pipes.domain.models import Entity, EntityVersion
        from pipes.access.models import UserResourceBinding
        from django.contrib.contenttypes.models import ContentType
        # Create project → project_run → model hierarchy
        self.project = Entity.objects.create(
            family='default', kind='project', name='test_proj_mr', created_by=self.user,
        )
        EntityVersion.objects.create(
            entity=self.project, version=1, is_current=True,
            metadata={'name': 'Test Project', 'title': 'Test Project',
                      'scheduled_start': '2025-01-01', 'scheduled_end': '2025-12-31',
                      'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com'}},
        )
        self.run_entity = Entity.objects.create(
            family='default', kind='project_run', name='run1', created_by=self.user,
        )
        EntityVersion.objects.create(
            entity=self.run_entity, version=1, is_current=True,
            metadata={'name': 'run1', 'description': 'Run 1',
                      'scheduled_start': '2025-03-01', 'scheduled_end': '2025-09-30'},
        )
        self.model_entity = Entity.objects.create(
            family='default', kind='model', name='dsgrid', created_by=self.user,
        )
        EntityVersion.objects.create(
            entity=self.model_entity, version=1, is_current=True,
            metadata={'name': 'dsgrid', 'type': 'Energy Demand', 'description': 'Demand model',
                      'modeling_team': 'demand_team',
                      'scheduled_start': '2025-03-01', 'scheduled_end': '2025-04-30'},
        )
        # Link hierarchy
        from pipes.domain.models import EntityRelationship
        EntityRelationship.objects.create(source=self.project, target=self.run_entity, label='runs', created_by=self.user)
        EntityRelationship.objects.create(source=self.run_entity, target=self.model_entity, label='requires', created_by=self.user)

        admin_role = AccessRole.objects.get(name='Admin')
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(user=self.user, content_type=ct, object_id=self.project.pk, role=admin_role)

        self.record = ConfigRecord.objects.create(
            name='mr-submit-cfg', data=MODEL_RUN_TOML, format='TOML', family='default',
            status=ConfigRecord.Status.VALIDATED, anchor=self.model_entity,
            context_kind='model_run', created_by=self.user, updated_by=self.user,
        )
        ct_cfg = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.get_or_create(user=self.user, content_type=ct_cfg, object_id=self.record.pk, defaults={'role': admin_role})
        self.url = reverse('myproject_config_record_update', kwargs={'pk': self.record.pk})

    def test_submit_model_run_creates_entity_linked_to_model(self):
        from pipes.domain.models import Entity as E, EntityRelationship
        response = self.client.post(self.url, {
            'action': 'submit',
            'name': 'mr-submit-cfg',
            'format': 'TOML',
            'content': MODEL_RUN_TOML,
        })
        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, ConfigRecord.Status.SUBMITTED)
        mr_entity = E.objects.filter(kind='model_run', name='dsgrid_baseline_2025').first()
        self.assertIsNotNone(mr_entity)
        link = EntityRelationship.objects.filter(
            source=self.model_entity, target=mr_entity, label='performs',
        ).first()
        self.assertIsNotNone(link)
        # Redirect points to project_model_detail
        self.assertIn('models', response['Location'])
