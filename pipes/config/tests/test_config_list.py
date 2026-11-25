from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse, NoReverseMatch

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.config.models import ConfigRecord
from pipes.family.models import Family


class ConfigRecordListViewTest(TestCase):

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        self.owner = User.objects.create_user(username='owner', password='pass')
        self.viewer = User.objects.create_user(username='viewer', password='pass')
        self.outsider = User.objects.create_user(username='outsider', password='pass')

    def _make_config(self, user, status=ConfigRecord.Status.DRAFT):
        return ConfigRecord.objects.create(name='cfg', format='TOML', family='default', created_by=user, status=status)

    def _bind_user(self, user, obj, role_name):
        role = AccessRole.objects.get(name=role_name)
        ct = ContentType.objects.get_for_model(obj.__class__)
        UserResourceBinding.objects.get_or_create(
            user=user, content_type=ct, object_id=obj.pk, defaults={'role': role}
        )

    def test_explicit_binding_surfaces_record(self):
        config = self._make_config(self.owner)
        self._bind_user(self.viewer, config, 'Viewer')
        self.client.force_login(self.viewer)
        response = self.client.get(reverse('myproject_config_record_list'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(config, response.context['config_records'])

    def test_no_binding_hides_record(self):
        config = self._make_config(self.owner)
        self.client.force_login(self.outsider)
        response = self.client.get(reverse('myproject_config_record_list'))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(config, response.context['config_records'])

    def test_entity_binding_alone_does_not_surface_config(self):
        """Access to an entity does NOT grant access to configs that reference it.
        Config access is controlled exclusively via UserResourceBinding on ConfigRecord."""
        from pipes.domain.models import Entity
        from django.contrib.contenttypes.models import ContentType
        from pipes.access.models import AccessRole, UserResourceBinding
        config = self._make_config(self.owner, status=ConfigRecord.Status.SUBMITTED)
        entity = Entity.objects.create(family='default', kind='project', name='Proj')
        config.entities.add(entity)
        ct_entity = ContentType.objects.get_for_model(Entity)
        viewer_role = AccessRole.objects.get(name='Viewer')
        UserResourceBinding.objects.create(
            user=self.viewer, content_type=ct_entity, object_id=entity.pk, role=viewer_role,
        )
        self.client.force_login(self.viewer)
        response = self.client.get(reverse('myproject_config_record_list'))
        self.assertEqual(response.status_code, 200)
        # No explicit ConfigRecord binding — config must NOT appear
        self.assertNotIn(config, response.context['config_records'])

    def test_unauthenticated_redirects_to_login(self):
        response = self.client.get(reverse('myproject_config_record_list'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/account/login/', response['Location'])


class CatalogConfigRoutesRetiredTests(TestCase):
    def test_catalog_config_record_list_url_no_longer_resolves(self):
        with self.assertRaises(NoReverseMatch):
            reverse('catalog_config_record_list')

    def test_catalog_config_record_create_url_no_longer_resolves(self):
        with self.assertRaises(NoReverseMatch):
            reverse('catalog_config_record_create')


class MyProjectConfigListHasNoCreateEntryPointTests(TestCase):
    """myproject_config_record_list never had its own "create" entry point —
    config creation is always reached from elsewhere (project pages, the
    catalog inventory pages' own "+ New" buttons, etc). Retiring the
    catalog-section routes must not cause this page to start rendering
    "New Config" / "Upload your first config" buttons it never showed
    before (see Task 7 review finding)."""

    def setUp(self):
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.user = User.objects.create_user(username='u1', password='pass')
        self.client.force_login(self.user)

    def test_empty_list_does_not_render_upload_first_config_button(self):
        response = self.client.get(reverse('myproject_config_record_list'))
        self.assertEqual(response.status_code, 200)
        self.assertQuerySetEqual(response.context['config_records'], [])
        self.assertNotContains(response, 'New Config')
        self.assertNotContains(response, 'Upload your first config')

    def test_non_empty_list_does_not_render_new_config_button(self):
        config = ConfigRecord.objects.create(
            name='cfg', format='TOML', family='default',
            created_by=self.user, status=ConfigRecord.Status.DRAFT,
        )
        ct = ContentType.objects.get_for_model(ConfigRecord)
        UserResourceBinding.objects.get_or_create(
            user=self.user, content_type=ct, object_id=config.pk,
            defaults={'role': AccessRole.objects.get(name='Admin')},
        )
        response = self.client.get(reverse('myproject_config_record_list'))
        self.assertEqual(response.status_code, 200)
        self.assertGreater(len(response.context['config_records']), 0)
        self.assertNotContains(response, 'New Config')
        self.assertNotContains(response, 'Upload your first config')
