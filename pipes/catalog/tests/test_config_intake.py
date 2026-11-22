import json

from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APITestCase

from pipes.access.models import UserResourceBinding
from pipes.catalog.models import CatalogItem
from pipes.catalog.tests.factories import default_metadata, make_roles, make_user
from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity, EntityVersion
from pipes.family.models import Family
from pipes.catalog.helpers.config_intake import extract_model_names


class ExtractModelNamesTests(TestCase):
    def _record(self, data, fmt='JSON', name='fallback-name', family='default'):
        return ConfigRecord(name=name, data=data, format=fmt, family=family, is_catalog=True)

    def test_extracts_names_from_catalog_models_key(self):
        record = self._record('{"catalog_models": [{"name": "wind-2029"}, {"name": "solar-2030"}]}')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['wind-2029', 'solar-2030'])
        self.assertFalse(result.parse_failed)

    def test_prefers_display_name_over_name(self):
        record = self._record('{"catalog_models": [{"name": "wind-2029", "display_name": "Wind 2029"}]}')
        self.assertEqual(extract_model_names(record, 'catalog_model').names, ['Wind 2029'])

    def test_extracts_dataset_names_from_catalog_datasets_key(self):
        record = self._record('{"catalog_datasets": [{"name": "load-curve"}]}')
        self.assertEqual(extract_model_names(record, 'catalog_dataset').names, ['load-curve'])

    def test_falls_back_to_ifac_tools_key_for_models(self):
        record = self._record('{"tools": [{"name": "ifac-tool-1"}]}', family='ifac')
        self.assertEqual(extract_model_names(record, 'catalog_model').names, ['ifac-tool-1'])

    def test_falls_back_to_ifac_datasets_key_for_datasets(self):
        record = self._record('{"datasets": [{"name": "ifac-dataset-1"}]}', family='ifac')
        self.assertEqual(extract_model_names(record, 'catalog_dataset').names, ['ifac-dataset-1'])

    def test_unparseable_content_sets_parse_failed_and_falls_back_to_record_name(self):
        record = self._record('{not valid json', name='broken-draft')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['broken-draft'])
        self.assertTrue(result.parse_failed)

    def test_missing_key_is_not_a_parse_failure(self):
        record = self._record('{"something_else": []}', name='no-models-yet')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['no-models-yet'])
        self.assertFalse(result.parse_failed)

    def test_empty_list_is_not_a_parse_failure(self):
        record = self._record('{"catalog_models": []}', name='empty-list')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['empty-list'])
        self.assertFalse(result.parse_failed)

    def test_skips_entries_with_no_name_but_keeps_valid_ones(self):
        record = self._record('{"catalog_models": [{"display_name": ""}, {"name": "valid-one"}]}')
        self.assertEqual(extract_model_names(record, 'catalog_model').names, ['valid-one'])

    def test_falls_back_to_record_name_when_all_entries_nameless(self):
        record = self._record('{"catalog_models": [{"foo": "bar"}]}', name='all-nameless')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['all-nameless'])
        self.assertFalse(result.parse_failed)

    def test_falls_back_to_record_name_when_key_is_not_a_list(self):
        record = self._record('{"catalog_models": "oops-a-string"}', name='wrong-type')
        result = extract_model_names(record, 'catalog_model')
        self.assertEqual(result.names, ['wrong-type'])
        self.assertFalse(result.parse_failed)


def _content(name, kind='catalog_model'):
    key = 'catalog_models' if kind == 'catalog_model' else 'catalog_datasets'
    item = dict(default_metadata(name, kind))
    item['catalog_schema'] = f'default_{kind}'
    return json.dumps({key: [item]})


def _ensure_family():
    Family.objects.get_or_create(
        name='default',
        defaults={'display_name': 'Default',
                  'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
    )


class ConfigIngestionMastersOnlyTests(TestCase):
    def setUp(self):
        make_roles()
        _ensure_family()
        self.user = make_user('submitter')
        self.client.force_login(self.user)

    def _record(self, name='cfg'):
        record = ConfigRecord.objects.create(
            name=name, data=_content('Master One'), format='JSON', family='default',
            status=ConfigRecord.Status.VALIDATED, created_by=self.user,
            updated_by=self.user, context_kind='catalog_model', is_catalog=True,
        )
        return record

    def _submit(self, record, **extra):
        return self.client.post(
            reverse('mycatalog_model_config_record_update', kwargs={'pk': record.pk}),
            {'action': 'submit', 'content': record.data, 'format': 'JSON', 'name': record.name,
             **extra}, follow=True,
        )

    def test_web_submit_creates_master_and_no_catalog_item(self):
        record = self._record()
        resp = self._submit(record)
        record.refresh_from_db()
        self.assertEqual(record.status, ConfigRecord.Status.SUBMITTED)
        entity = Entity.objects.get(kind='catalog_model', name='Master One')
        ev = EntityVersion.objects.get(entity=entity)
        self.assertEqual((ev.version, ev.is_current), (1, True))
        self.assertEqual(CatalogItem.objects.count(), 0)
        self.assertIn(entity, record.entities.all())
        msgs = [str(m) for m in resp.context['messages']]
        self.assertIn(
            'Config submitted. 1 catalog model created. A catalog Admin can now add it to a catalog.',
            msgs)

    def test_submit_grants_owner_admin_binding(self):
        self._submit(self._record())
        entity = Entity.objects.get(kind='catalog_model', name='Master One')
        urb = UserResourceBinding.objects.get(
            user=self.user, content_type=ContentType.objects.get_for_model(Entity),
            object_id=entity.pk)
        self.assertEqual(urb.role.name, 'Admin')

    def test_resubmit_of_submitted_record_is_noop(self):
        record = self._record()
        self._submit(record)
        self._submit(record)
        self.assertEqual(Entity.objects.filter(kind='catalog_model').count(), 1)


class ConfigSubmitAPIMastersOnlyTests(APITestCase):
    def setUp(self):
        make_roles()
        _ensure_family()
        self.user = make_user('apiuser')
        self.client.force_authenticate(user=self.user)

    def _post(self, **extra):
        return self.client.post('/api/config/submit/', {
            'content': _content('Api Master'), 'format': 'JSON', 'name': 'api-cfg',
            'kind': 'catalog_model', **extra}, format='json')

    def test_api_submit_returns_entities_key(self):
        resp = self._post()
        self.assertEqual(resp.status_code, 201, resp.data)
        entity = Entity.objects.get(name='Api Master')
        self.assertEqual(resp.data['entities'], [entity.pk])
        self.assertNotIn('catalog_items', resp.data)
        self.assertEqual(CatalogItem.objects.count(), 0)

    def test_api_submit_with_catalog_field_400(self):
        resp = self._post(catalog=1)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data['error'], 'catalog_param_removed')
        self.assertEqual(
            resp.data['message'],
            'Items are no longer attached to a catalog at submission. Ask a catalog Admin to add them.')
        self.assertFalse(Entity.objects.filter(name='Api Master').exists())


class ProjectKindCatalogFlaggedSubmitTests(TestCase):
    def test_project_submit_with_is_catalog_creates_no_catalog_item(self):
        from pipes.config.tests.test_submit_api import VALID_TOML
        make_roles()
        _ensure_family()
        user = make_user('projsubmitter')
        self.client.force_login(user)
        record = ConfigRecord.objects.create(
            name='proj-cfg', data=VALID_TOML, format='TOML', family='default',
            status=ConfigRecord.Status.VALIDATED, created_by=user, updated_by=user,
            context_kind='project', is_catalog=True,
        )
        self.client.post(
            reverse('myproject_config_record_update', kwargs={'pk': record.pk}),
            {'action': 'submit', 'content': VALID_TOML, 'format': 'TOML', 'name': 'proj-cfg'},
        )
        record.refresh_from_db()
        self.assertEqual(record.status, ConfigRecord.Status.SUBMITTED)
        self.assertTrue(Entity.objects.filter(kind='project', name='testproj').exists())
        self.assertEqual(CatalogItem.objects.count(), 0)
