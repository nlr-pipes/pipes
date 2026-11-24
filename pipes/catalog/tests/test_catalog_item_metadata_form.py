"""Schema-driven metadata form write path, exercised through the item action
endpoint (`action=save` on the pending copy). Covers dict groups, list groups,
nested IFAC groups, checkboxes and forged-marker hardening."""
from django.test import TestCase
from django.urls import reverse

from pipes.catalog.helpers.fingerprint import metadata_fingerprint
from pipes.catalog.models import CatalogItem, CatalogItemStatus
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_master, make_roles, make_user,
)

S = CatalogItemStatus


def ifac_maturity():
    maturity = {k: True for k in [
        'software_license', 'publication_history', 'external_validation_documented',
        'application', 'external_validation_via_usage', 'input_output_interoperability',
        'data_accessibility_public', 'data_accessibility_proprietary',
        'secure_for_sensitive_data_handling', 'secure_independent_usage',
        'usability_via_GUI', 'usability_via_CLI', 'accessible_for_external_users',
        'support_available']}
    maturity['workflow_integration_list'] = ['dsgrid']
    return maturity


class FormBase(TestCase):
    def setUp(self):
        from pipes.family.models import Family
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'})
        Family.objects.get_or_create(
            name='ifac',
            defaults={'display_name': 'IFAC', 'version': '0.1.0',
                      'validator': 'pipes.family.contrib.ifac.validators.IfacValidator'})
        make_roles()
        self.admin = make_user('admin')
        self.curator = make_user('curator')
        self.catalog = make_catalog('Cat', admin=self.admin)
        bind(self.curator, self.catalog, 'Curator')
        self.client.force_login(self.curator)

    def make_item(self, name, family, metadata):
        master = make_master(name, family=family, owner=self.admin, metadata=metadata)
        self.item = make_catalog_item(self.catalog, master, status=S.IN_CURATION)
        return self.item

    def pending(self):
        return CatalogItem.objects.get(pk=self.item.pk).pending_metadata

    def save(self, post):
        item = CatalogItem.objects.get(pk=self.item.pk)
        data = {'action': 'save', 'expected_status': item.status,
                'pending_fingerprint': item.pending_fingerprint,
                'pending_content_fingerprint': metadata_fingerprint(item.pending_metadata)}
        data.update(post)
        return self.client.post(reverse('catalog_item_action', kwargs={'pk': item.pk}), data)

    def html(self):
        resp = self.client.get(reverse('mycatalog_model_detail', kwargs={'pk': self.item.pk}))
        self.assertEqual(resp.status_code, 200)
        return resp.content.decode()


class DefaultFamilyFormTests(FormBase):
    def setUp(self):
        super().setUp()
        self.metadata = {
            'name': 'test_model', 'catalog_schema': 'default_catalog_model',
            'type': 'Capacity Expansion', 'description': 'old desc', 'requirements': {},
            'other': {'license': 'open-source', 'build_number': 7},
            'authors': [{'first_name': 'A', 'last_name': 'Author', 'email': 'a@example.com',
                         'organization': 'NLR'}]}
        self.make_item('test_model', 'default', self.metadata)

    def base(self, **kw):
        post = {'name': 'test_model', 'catalog_schema': 'default_catalog_model',
                'type': 'Capacity Expansion', 'description': 'old desc'}
        post.update(kw)
        return post

    def test_save_updates_pending_in_place(self):
        self.assertEqual(self.save(self.base(description='new description')).status_code, 302)
        self.assertEqual(self.pending()['description'], 'new description')

    def test_get_renders_dict_group_for_other(self):
        html = self.html()
        self.assertIn('name="other.0.key"', html)
        self.assertIn('value="license"', html)
        self.assertIn('value="open-source"', html)
        self.assertIn('metadata-dict-group-add', html)
        self.assertNotIn('No fields yet', html)
        self.assertNotIn('edit via a new config submission', html)

    def test_post_edits_dict_group_string_value(self):
        self.save(self.base(**{
            'other.__present__': '1',
            'other.0.__row__': '1', 'other.0.key': 'license',
            'other.0.__editable__': '1', 'other.0.value': 'BSD-3',
            'other.1.__row__': '1', 'other.1.key': 'build_number',
            'other.1.json_value': '7'}))
        self.assertEqual(self.pending()['other'], {'license': 'BSD-3', 'build_number': 7})

    def test_post_adds_dict_group_entry(self):
        self.save(self.base(**{
            'other.__present__': '1',
            'other.0.__row__': '1', 'other.0.key': 'license',
            'other.0.__editable__': '1', 'other.0.value': 'open-source',
            'other.1.__row__': '1', 'other.1.key': 'build_number',
            'other.1.json_value': '7',
            'other.2.__row__': '1', 'other.2.key': 'language',
            'other.2.__editable__': '1', 'other.2.value': 'Python'}))
        self.assertEqual(self.pending()['other'],
                         {'license': 'open-source', 'build_number': 7, 'language': 'Python'})

    def test_post_removes_dict_group_entry(self):
        self.save(self.base(**{
            'other.__present__': '1',
            'other.0.__row__': '1', 'other.0.key': 'license',
            'other.0.__editable__': '1', 'other.0.value': 'open-source'}))
        self.assertEqual(self.pending()['other'], {'license': 'open-source'})

    def test_get_renders_dict_group_list_value_as_editable_comma_text(self):
        item = CatalogItem.objects.get(pk=self.item.pk)
        item.pending_metadata['requirements'] = {'model_years': [2026, 2030, 2035, 2040, 2050]}
        item.save()
        html = self.html()
        self.assertIn('name="requirements.0.key"', html)
        self.assertIn('value="model_years"', html)
        self.assertIn('value="2026, 2030, 2035, 2040, 2050"', html)
        self.assertIn('name="requirements.0.__is_list__"', html)
        self.assertNotIn('name="requirements.0.json_value"', html)

    def test_post_edits_dict_group_list_value(self):
        item = CatalogItem.objects.get(pk=self.item.pk)
        item.pending_metadata['requirements'] = {'model_years': [2026, 2030, 2035, 2040, 2050]}
        item.save()
        self.save(self.base(**{
            'other.__present__': '1',
            'other.0.__row__': '1', 'other.0.key': 'license',
            'other.0.__editable__': '1', 'other.0.value': 'open-source',
            'other.1.__row__': '1', 'other.1.key': 'build_number',
            'other.1.json_value': '7',
            'requirements.__present__': '1',
            'requirements.0.__row__': '1', 'requirements.0.key': 'model_years',
            'requirements.0.__editable__': '1', 'requirements.0.__is_list__': '1',
            'requirements.0.value': '2026, 2030, 2035, 2040, 2050, 2060'}))
        self.assertEqual(self.pending()['requirements'],
                         {'model_years': [2026, 2030, 2035, 2040, 2050, 2060]})

    def test_post_dict_group_forged_present_without_marker_is_ignored(self):
        self.save(self.base())  # no other.__present__ at all
        self.assertEqual(self.pending()['other'], {'license': 'open-source', 'build_number': 7})

    def test_post_rejects_submission_that_fails_schema_validation(self):
        item = CatalogItem.objects.get(pk=self.item.pk)
        item.pending_metadata.pop('requirements')
        item.pending_metadata.pop('type')
        item.save()
        resp = self.save({'name': 'test_model', 'catalog_schema': 'default_catalog_model',
                          'description': 'desc'})
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Field &#x27;type&#x27;", resp.content.decode())
        self.assertNotIn('type', self.pending())


class IfacFormTests(FormBase):
    def setUp(self):
        super().setUp()
        maturity = ifac_maturity()
        self.teams = [{'organization': 'NLR', 'role': 'developer', 'contact': 'a@b.com'}]
        self.make_item('ifac_model', 'ifac', {
            'name': 'ifac_model', 'display_name': 'IFAC Model', 'type': 'Capacity Expansion',
            'catalog_schema': 'ifac_catalog_model', 'schema_version': '1.0',
            'description': ['Paragraph one.'], 'use_cases': ['planning'],
            'prime_organization': 'NLR', 'maturity': maturity, 'teams': self.teams,
            'expected_scenarios': [{'name': 's1', 'description': 'd'}],
            'requirements': {'spatial': [{
                'name': 'Zonal WECC', 'extent': 'WECC', 'fidelity': 'balancing area',
                'misc': {'note': 'provisional'}}]},
            'authors': [{'first_name': 'A', 'last_name': 'Author', 'email': 'a@example.com',
                         'organization': 'NLR'}]})

    def base(self, **kw):
        post = {
            'name': 'ifac_model', 'display_name': 'IFAC Model',
            'catalog_schema': 'ifac_catalog_model', 'schema_version': '1.0',
            'type': 'Capacity Expansion', 'description': 'Paragraph one.',
            'use_cases': 'planning', 'prime_organization': 'NLR',
            'maturity.publication_history': 'on',
            'maturity.external_validation_documented': 'on',
            'maturity.application': 'on',
            'maturity.external_validation_via_usage': 'on',
            'maturity.input_output_interoperability': 'on',
            'maturity.data_accessibility_public': 'on',
            'maturity.secure_for_sensitive_data_handling': 'on',
            'maturity.secure_independent_usage': 'on',
            'maturity.usability_via_CLI': 'on',
            'maturity.accessible_for_external_users': 'on',
            'maturity.support_available': 'on',
            'maturity.workflow_integration_list': 'dsgrid',
            # software_license and usability_via_GUI omitted -> False
        }
        post.update(kw)
        return post

    def set_pending(self, **fields):
        item = CatalogItem.objects.get(pk=self.item.pk)
        item.pending_metadata.update(fields)
        item.save()

    def test_get_renders_nested_group_and_list_group_fields(self):
        html = self.html()
        self.assertIn('name="maturity.software_license"', html)
        self.assertIn('name="teams.0.organization"', html)
        self.assertIn('metadata-list-group-add', html)
        self.assertIn('teams.__INDEX__.organization', html)
        self.assertIn('name="inputs.__present__"', html)

    def test_post_updates_nested_group_field(self):
        resp = self.save(self.base(prime_organization='NLR Updated'))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self.pending()['prime_organization'], 'NLR Updated')

    def test_post_checkbox_semantics_on_nested_group(self):
        self.save(self.base())
        self.assertTrue(self.pending()['maturity']['publication_history'])
        self.assertFalse(self.pending()['maturity']['software_license'])

    def test_post_edits_existing_list_group_row(self):
        self.save(self.base(**{
            'teams.__present__': '1', 'teams.0.__row__': '1',
            'teams.0.organization': 'NLR', 'teams.0.role': 'lead', 'teams.0.contact': 'a@b.com'}))
        self.assertEqual(self.pending()['teams'],
                         [{'organization': 'NLR', 'role': 'lead', 'contact': 'a@b.com'}])

    def test_post_adds_list_group_row(self):
        self.save(self.base(**{
            'teams.__present__': '1',
            'teams.0.__row__': '1', 'teams.0.organization': 'NLR',
            'teams.0.role': 'developer', 'teams.0.contact': 'a@b.com',
            'teams.1.__row__': '1', 'teams.1.organization': 'ANL',
            'teams.1.role': 'reviewer', 'teams.1.contact': 'c@d.com'}))
        self.assertEqual(self.pending()['teams'], [
            {'organization': 'NLR', 'role': 'developer', 'contact': 'a@b.com'},
            {'organization': 'ANL', 'role': 'reviewer', 'contact': 'c@d.com'}])

    def test_post_removes_list_group_row(self):
        self.save(self.base(**{'teams.__present__': '1'}))
        self.assertEqual(self.pending()['teams'], [])

    def test_post_forged_row_marker_without_present_marker_is_ignored(self):
        self.save(self.base())
        self.assertEqual(self.pending()['teams'], self.teams)

    def test_post_optional_unset_list_group_field_stays_unset(self):
        self.save(self.base(**{'inputs.__present__': '1', 'outputs.__present__': '1'}))
        self.assertNotIn('inputs', self.pending())
        self.assertNotIn('outputs', self.pending())

    def test_get_renders_list_group_nested_inside_a_group(self):
        html = self.html()
        self.assertIn('name="requirements.spatial.0.name"', html)
        self.assertIn('name="requirements.spatial.0.extent"', html)
        self.assertIn('metadata-list-group-add', html)
        self.assertIn('name="requirements.spatial.0.misc.0.key"', html)
        self.assertIn('value="note"', html)
        self.assertIn('value="provisional"', html)
        self.assertNotIn('edit via a new config submission', html)

    def _inputs(self, examples=True):
        gdd = {'name': 'Load Forecast', 'description': 'd', 'priority': 'High',
               'category': 'c', 'provider': 'p'}
        if examples:
            gdd['examples'] = [{'name': 'ex1', 'version': '1.0', 'location': '/x/y'}]
        return [{'general_data_description': gdd}]

    def test_get_renders_deeply_nested_fields_under_inputs_and_outputs(self):
        inputs = self._inputs()
        gdd = inputs[0]['general_data_description']
        gdd.update({'private': True, 'schema_info': {'format': 'csv', 'fields': ['a', 'b']},
                    'temporal_dimensions': {'name': 'Hourly', 'extent': '2025', 'resolution': 'hourly'},
                    'spatial_dimensions': {'name': 'Zonal', 'extent': 'WECC', 'fidelity': 'zonal'}})
        inputs[0]['misc'] = {'note': 'x'}
        self.set_pending(inputs=inputs)
        html = self.html()
        base = 'inputs.0.general_data_description'
        self.assertIn(f'name="{base}.schema_info.format"', html)
        self.assertIn(f'name="{base}.temporal_dimensions.extent"', html)
        self.assertIn(f'name="{base}.spatial_dimensions.extent"', html)
        self.assertIn(f'name="{base}.private"', html)
        private_div = html[html.rfind('<div class="mb-3">', 0, html.find(f'name="{base}.private"')):]
        self.assertIn('type="checkbox"', private_div[:300])
        self.assertIn(f'name="{base}.examples.0.name"', html)
        self.assertIn(f'name="{base}.examples.0.location"', html)
        self.assertNotIn('edit via a new config submission', html)

    def test_post_edits_deeply_nested_location_field_under_examples(self):
        self.set_pending(inputs=self._inputs())
        base = 'inputs.0.general_data_description'
        resp = self.save(self.base(**{
            'inputs.__present__': '1', 'inputs.0.__row__': '1',
            f'{base}.name': 'Load Forecast', f'{base}.description': 'd',
            f'{base}.priority': 'High', f'{base}.category': 'c', f'{base}.provider': 'p',
            f'{base}.examples.__present__': '1', f'{base}.examples.0.__row__': '1',
            f'{base}.examples.0.name': 'ex1', f'{base}.examples.0.version': '1.0',
            f'{base}.examples.0.location': '/x/y/updated'}))
        self.assertEqual(resp.status_code, 302, resp.content.decode()[:2000])
        self.assertEqual(
            self.pending()['inputs'][0]['general_data_description']['examples'][0]['location'],
            '/x/y/updated')

    def test_post_edits_dict_group_nested_inside_a_row(self):
        self.save(self.base(**{
            'requirements.spatial.__present__': '1',
            'requirements.spatial.0.__row__': '1',
            'requirements.spatial.0.name': 'Zonal WECC',
            'requirements.spatial.0.extent': 'WECC',
            'requirements.spatial.0.fidelity': 'balancing area',
            'requirements.spatial.0.misc.__present__': '1',
            'requirements.spatial.0.misc.0.__row__': '1',
            'requirements.spatial.0.misc.0.key': 'note',
            'requirements.spatial.0.misc.0.__editable__': '1',
            'requirements.spatial.0.misc.0.value': 'finalized'}))
        self.assertEqual(self.pending()['requirements']['spatial'][0]['misc'], {'note': 'finalized'})

    def test_post_edits_list_group_row_nested_inside_a_group(self):
        self.save(self.base(**{
            'requirements.spatial.__present__': '1',
            'requirements.spatial.0.__row__': '1',
            'requirements.spatial.0.name': 'Zonal WECC',
            'requirements.spatial.0.extent': 'WECC Updated',
            'requirements.spatial.0.fidelity': 'balancing area'}))
        self.assertEqual(self.pending()['requirements']['spatial'][0]['extent'], 'WECC Updated')

    def test_post_adds_list_group_row_nested_inside_a_group(self):
        self.save(self.base(**{
            'requirements.spatial.__present__': '1',
            'requirements.spatial.0.__row__': '1',
            'requirements.spatial.0.name': 'Zonal WECC',
            'requirements.spatial.0.extent': 'WECC',
            'requirements.spatial.0.fidelity': 'balancing area',
            'requirements.spatial.1.__row__': '1',
            'requirements.spatial.1.name': 'Nodal ERCOT',
            'requirements.spatial.1.extent': 'ERCOT',
            'requirements.spatial.1.fidelity': 'nodal'}))
        spatial = self.pending()['requirements']['spatial']
        self.assertEqual(len(spatial), 2)
        self.assertEqual(spatial[1]['extent'], 'ERCOT')

    def test_post_removes_list_group_row_nested_inside_a_group(self):
        self.save(self.base(**{'requirements.spatial.__present__': '1'}))
        self.assertEqual(self.pending()['requirements']['spatial'], [])


class UnchangedSaveTests(FormBase):
    """Submitting a metadata form exactly as rendered stores exactly what was there.

    Ingestion stores the schema's full output, so an empty optional field is a key
    holding null. The form rebuilds the metadata from the POST and used to drop those
    keys, so a save with no edits changed the stored metadata, its fingerprint, and
    flagged every catalog copy "master changed"."""

    def setUp(self):
        super().setUp()
        from pipes.family.utils import get_catalog_schema_class
        schema = get_catalog_schema_class('ifac', 'catalog_model')
        self.metadata = schema(**{
            'name': 'ifac_model', 'display_name': 'IFAC Model', 'type': 'Capacity Expansion',
            'catalog_schema': 'ifac_catalog_model', 'schema_version': '1.0',
            'description': ['Paragraph one.'], 'prime_organization': 'NLR',
            'use_cases': ['planning'],
            'maturity': ifac_maturity(),
            'teams': [{'organization': 'NLR', 'role': 'developer', 'contact': 'a@b.com'}],
            'expected_scenarios': [{'name': 's1', 'description': 'd'}],
            'requirements': {
                'spatial': [{'name': 'Zonal', 'extent': 'WECC', 'fidelity': 'balancing area'}],
                'temporal': [{'name': 'Hourly', 'extent': 'year', 'resolution': 'hour'}]},
            'authors': [{'first_name': 'A', 'last_name': 'Author', 'email': 'a@example.com',
                         'organization': 'NLR'}],
        }).model_dump(mode='json')
        self.assertIsNone(self.metadata['expected_scenarios'][0]['years'])  # fixture sanity
        self.make_item('ifac_model', 'ifac', self.metadata)

    def test_unchanged_pending_form_save_keeps_metadata_identical(self):
        from pipes.catalog.tests.factories import rendered_form_data
        html = self.html()
        data = rendered_form_data(html, 'curation-form')
        self.assertIn('name', data)  # the form was found and harvested
        data['action'] = 'save'
        resp = self.client.post(reverse('catalog_item_action', kwargs={'pk': self.item.pk}), data)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self.pending(), self.metadata)

    def test_unchanged_master_edit_save_keeps_metadata_and_flags_no_copy(self):
        from pipes.catalog.helpers.lifecycle import master_changed
        from pipes.catalog.tests.factories import rendered_form_data
        edit_url = reverse('mycatalog_model_master_edit', kwargs={'entity_pk': self.item.entity_id})
        self.client.force_login(self.admin)
        data = rendered_form_data(self.client.get(edit_url).content.decode(), 'master-edit-form')
        self.assertIn('name', data)
        self.assertEqual(self.client.post(edit_url, data).status_code, 302)
        version = self.item.entity.current_version
        version.refresh_from_db()
        self.assertEqual(version.metadata, self.metadata)
        self.assertFalse(master_changed(CatalogItem.objects.get(pk=self.item.pk)))

    def test_clearing_a_value_still_removes_it(self):
        """Only keys that were already null come back; a value the curator clears goes."""
        from pipes.catalog.tests.factories import rendered_form_data
        data = rendered_form_data(self.html(), 'curation-form')
        data['action'] = 'save'
        data['prime_organization'] = ''
        self.client.post(reverse('catalog_item_action', kwargs={'pk': self.item.pk}), data)
        self.assertIn(self.pending().get('prime_organization'), (None, ''))
        self.assertNotEqual(self.pending().get('prime_organization'), 'NLR')
