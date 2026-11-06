from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogItem
from pipes.catalog.helpers.utils import get_visible_catalog_items
from pipes.domain.models import Entity, EntityVersion
from pipes.family.models import Family


def make_item(name='test', user=None):
    e = Entity.objects.create(family='default', kind='catalog_model', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'type': 'Capacity Expansion', 'description': 'desc',
                  'requirements': {}, 'other': {},
                  'authors': [{'first_name': 'A', 'last_name': 'Author', 'email': 'a@example.com',
                               'organization': 'NLR'}]},
    )
    return CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user)


def make_public_catalog(items):
    cat = Catalog.objects.create(name='Public', is_public=True)
    cat.items.set(items)
    return cat


def set_curation_status(catalog, item, status):
    CatalogCurationItem.objects.update_or_create(
        catalog=catalog, item=item, defaults={'status': status},
    )


class GetVisibleCatalogItemsCuratedOnlyTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='viewer', password='pass')
        self.curated = make_item('curated')
        self.pending = make_item('pending')
        self.in_curation = make_item('in_curation')
        catalog = make_public_catalog([self.curated, self.pending, self.in_curation])
        set_curation_status(catalog, self.curated, CatalogCurationItem.Status.CURATED)
        set_curation_status(catalog, self.in_curation, CatalogCurationItem.Status.IN_CURATION)
        # self.pending stays at the default Uncurated status.

    def test_curated_only_true_hides_noncurated(self):
        qs = get_visible_catalog_items(self.user, 'catalog_model', curated_only=True)
        pks = list(qs.values_list('pk', flat=True))
        self.assertIn(self.curated.pk, pks)
        self.assertNotIn(self.pending.pk, pks)
        self.assertNotIn(self.in_curation.pk, pks)

    def test_curated_only_false_shows_all(self):
        qs = get_visible_catalog_items(self.user, 'catalog_model', curated_only=False)
        pks = list(qs.values_list('pk', flat=True))
        self.assertIn(self.curated.pk, pks)
        self.assertIn(self.pending.pk, pks)
        self.assertIn(self.in_curation.pk, pks)

    def test_default_is_curated_only(self):
        qs = get_visible_catalog_items(self.user, 'catalog_model')
        pks = list(qs.values_list('pk', flat=True))
        self.assertIn(self.curated.pk, pks)
        self.assertNotIn(self.pending.pk, pks)

    def test_anonymous_user_sees_only_curated(self):
        from django.contrib.auth.models import AnonymousUser
        anon = AnonymousUser()
        qs = get_visible_catalog_items(anon, 'catalog_model')
        pks = list(qs.values_list('pk', flat=True))
        self.assertIn(self.curated.pk, pks)
        self.assertNotIn(self.pending.pk, pks)

    def test_non_admin_cannot_see_uncurated_in_browse(self):
        """Non-admin authenticated users should only see curated items in CatalogBrowseView."""
        from django.urls import reverse
        catalog = make_public_catalog([self.curated, self.pending])
        # Curation status is per-catalog — this is a new catalog, so re-set
        # self.curated's status here rather than relying on setUp's catalog.
        set_curation_status(catalog, self.curated, CatalogCurationItem.Status.CURATED)
        self.client.force_login(self.user)
        response = self.client.get(reverse('catalog_browse', kwargs={'pk': catalog.pk}))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn(self.curated.entity_version.metadata['name'], content)
        self.assertNotIn(self.pending.entity_version.metadata['name'], content)


class CatalogItemEditViewTest(TestCase):

    def setUp(self):
        self.admin_role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        self.viewer_role, _ = AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        self.admin_user = User.objects.create_user(username='admin', password='pass')
        self.viewer_user = User.objects.create_user(username='viewer', password='pass')
        # CatalogItemEditView resolves the Pydantic schema class for a save
        # via get_catalog_schema_class(family, kind), which reads this row.
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )

        e = Entity.objects.create(family='default', kind='catalog_model', name='test_model',
                                  created_by=self.admin_user)
        self.ev = EntityVersion.objects.create(
            entity=e, version=1, is_current=True,
            metadata={'name': 'test_model', 'catalog_schema': 'default_catalog_model',
                      'type': 'Capacity Expansion',
                      'description': 'old desc', 'requirements': {},
                      'other': {'license': 'open-source', 'build_number': 7},
                      'authors': [{'first_name': 'A', 'last_name': 'Author', 'email': 'a@example.com',
                                   'organization': 'NLR'}]},
        )
        self.item = CatalogItem.objects.create(
            entity=e, entity_version=self.ev, created_by=self.admin_user,
        )
        cat = Catalog.objects.create(name='C', is_public=False, created_by=self.admin_user)
        cat.items.add(self.item)
        ct_entity = ContentType.objects.get_for_model(Entity)
        # Bind admin_user as Admin on the Entity — get_user_role_on_catalog_item checks URB on Entity.
        UserResourceBinding.objects.get_or_create(
            user=self.admin_user, content_type=ct_entity, object_id=e.pk,
            defaults={'role': self.admin_role},
        )
        UserResourceBinding.objects.get_or_create(
            user=self.viewer_user, content_type=ct_entity, object_id=e.pk,
            defaults={'role': self.viewer_role},
        )
        self.model_edit_url = reverse('mycatalog_model_edit', kwargs={'pk': self.item.pk})

    def test_login_required(self):
        response = self.client.get(self.model_edit_url)
        self.assertEqual(response.status_code, 302)

    def test_non_admin_gets_403(self):
        self.client.force_login(self.viewer_user)
        response = self.client.get(self.model_edit_url)
        self.assertEqual(response.status_code, 403)

    def test_admin_can_get_edit_page(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.model_edit_url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('entry', response.context)

    def test_post_updates_metadata_in_place(self):
        self.client.force_login(self.admin_user)
        ev_pk_before = self.ev.pk
        self.client.post(self.model_edit_url, {
            'name': 'test_model',
            'catalog_schema': 'default_catalog_model',
            'type': 'Capacity Expansion',
            'description': 'new description',
        })
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.pk, ev_pk_before)  # same row, not a new version
        self.assertEqual(self.ev.metadata['description'], 'new description')

    def test_get_renders_dict_group_for_other(self):
        """`other` is a plain dict with no fixed sub-schema — editable as
        key/value rows: the existing string value is a real text input,
        the non-string value is a disabled input round-tripped via a
        hidden JSON field, and an Add Entry control is always present."""
        self.client.force_login(self.admin_user)
        response = self.client.get(self.model_edit_url)
        html = response.content.decode()
        self.assertIn('name="other.0.key"', html)
        self.assertIn('value="license"', html)
        self.assertIn('value="open-source"', html)
        self.assertIn('metadata-dict-group-add', html)
        self.assertNotIn('No fields yet', html)
        self.assertNotIn('edit via a new config submission', html)

    def test_post_edits_dict_group_string_value(self):
        self.client.force_login(self.admin_user)
        self.client.post(self.model_edit_url, {
            'status': 'curated', 'note': '',
            'name': 'test_model', 'catalog_schema': 'default_catalog_model',
            'type': 'Capacity Expansion', 'description': 'old desc',
            'other.__present__': '1',
            'other.0.__row__': '1', 'other.0.key': 'license',
            'other.0.__editable__': '1', 'other.0.value': 'BSD-3',
            'other.1.__row__': '1', 'other.1.key': 'build_number',
            'other.1.json_value': '7',
        })
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.metadata['other'], {'license': 'BSD-3', 'build_number': 7})

    def test_post_adds_dict_group_entry(self):
        self.client.force_login(self.admin_user)
        self.client.post(self.model_edit_url, {
            'status': 'curated', 'note': '',
            'name': 'test_model', 'catalog_schema': 'default_catalog_model',
            'type': 'Capacity Expansion', 'description': 'old desc',
            'other.__present__': '1',
            'other.0.__row__': '1', 'other.0.key': 'license',
            'other.0.__editable__': '1', 'other.0.value': 'open-source',
            'other.1.__row__': '1', 'other.1.key': 'build_number',
            'other.1.json_value': '7',
            'other.2.__row__': '1', 'other.2.key': 'language',
            'other.2.__editable__': '1', 'other.2.value': 'Python',
        })
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.metadata['other'],
                         {'license': 'open-source', 'build_number': 7, 'language': 'Python'})

    def test_post_removes_dict_group_entry(self):
        """Simulates a client-side Remove: the row is simply absent from
        the submission, same as a removed list_group row."""
        self.client.force_login(self.admin_user)
        self.client.post(self.model_edit_url, {
            'status': 'curated', 'note': '',
            'name': 'test_model', 'catalog_schema': 'default_catalog_model',
            'type': 'Capacity Expansion', 'description': 'old desc',
            'other.__present__': '1',
            'other.0.__row__': '1', 'other.0.key': 'license',
            'other.0.__editable__': '1', 'other.0.value': 'open-source',
            # build_number row omitted -> removed
        })
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.metadata['other'], {'license': 'open-source'})

    def test_get_renders_dict_group_list_value_as_editable_comma_text(self):
        """A dict_group key whose existing value is a list of scalars (e.g.
        `requirements.model_years: [2026, 2030, ...]`) renders as an editable
        comma-separated text input, not the disabled JSON round-trip used for
        other non-string shapes."""
        self.ev.metadata['requirements'] = {'model_years': [2026, 2030, 2035, 2040, 2050]}
        self.ev.save(update_fields=['metadata'])
        self.client.force_login(self.admin_user)
        response = self.client.get(self.model_edit_url)
        html = response.content.decode()
        self.assertIn('name="requirements.0.key"', html)
        self.assertIn('value="model_years"', html)
        self.assertIn('value="2026, 2030, 2035, 2040, 2050"', html)
        self.assertIn('name="requirements.0.__is_list__"', html)
        self.assertNotIn('name="requirements.0.json_value"', html)

    def test_post_edits_dict_group_list_value(self):
        self.ev.metadata['requirements'] = {'model_years': [2026, 2030, 2035, 2040, 2050]}
        self.ev.save(update_fields=['metadata'])
        self.client.force_login(self.admin_user)
        self.client.post(self.model_edit_url, {
            'status': 'curated', 'note': '',
            'name': 'test_model', 'catalog_schema': 'default_catalog_model',
            'type': 'Capacity Expansion', 'description': 'old desc',
            'other.__present__': '1',
            'other.0.__row__': '1', 'other.0.key': 'license',
            'other.0.__editable__': '1', 'other.0.value': 'open-source',
            'other.1.__row__': '1', 'other.1.key': 'build_number',
            'other.1.json_value': '7',
            'requirements.__present__': '1',
            'requirements.0.__row__': '1', 'requirements.0.key': 'model_years',
            'requirements.0.__editable__': '1', 'requirements.0.__is_list__': '1',
            'requirements.0.value': '2026, 2030, 2035, 2040, 2050, 2060',
        })
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.metadata['requirements'], {'model_years': [2026, 2030, 2035, 2040, 2050, 2060]})

    def test_post_dict_group_forged_present_without_marker_is_ignored(self):
        self.client.force_login(self.admin_user)
        post = {
            'status': 'curated', 'note': '',
            'name': 'test_model', 'catalog_schema': 'default_catalog_model',
            'type': 'Capacity Expansion', 'description': 'old desc',
        }  # no other.__present__ at all
        self.client.post(self.model_edit_url, post)
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.metadata['other'], {'license': 'open-source', 'build_number': 7})

    def test_post_rejects_submission_that_fails_schema_validation(self):
        """Unlike the old hand-written field list, the schema-driven view
        re-validates the full merged metadata before saving — including
        fields the form itself never touches. A record whose stored metadata
        was already missing a required field (e.g. created before that field
        existed) must be rejected on save, not silently written as-is."""
        self.ev.metadata.pop('requirements')  # required, read/write as an open dict group
        # Make it genuinely absent rather than just empty, by removing the key
        # entirely and also dropping 'type' — a required scalar — so the
        # merged metadata fails Pydantic validation regardless of this
        # schema's optional/required nested shapes.
        self.ev.metadata.pop('type')
        self.ev.save(update_fields=['metadata'])

        self.client.force_login(self.admin_user)
        response = self.client.post(self.model_edit_url, {
            'name': 'test_model', 'catalog_schema': 'default_catalog_model',
            'description': 'desc',
            # 'type' intentionally omitted — required, no existing value, no submitted value
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn("Field &#x27;type&#x27;", response.content.decode())
        self.ev.refresh_from_db()
        self.assertNotIn('type', self.ev.metadata)  # unchanged — still missing


class CatalogItemEditViewIfacSchemaTest(TestCase):
    """Covers the parts of the schema-driven form the default-family tests
    above can't exercise: nested-group fields (maturity), a boolean checkbox
    grid, and repeatable-row editing of a top-level list-of-objects field
    (teams) — add row, edit a row, remove a row."""

    def setUp(self):
        self.admin_role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        self.admin_user = User.objects.create_user(username='ifac_admin', password='pass')
        Family.objects.get_or_create(
            name='ifac',
            defaults={'display_name': 'IFAC', 'version': '0.1.0',
                      'validator': 'pipes.family.contrib.ifac.validators.IfacValidator'},
        )

        maturity = {k: True for k in [
            'software_license', 'publication_history', 'external_validation_documented',
            'application', 'external_validation_via_usage', 'input_output_interoperability',
            'data_accessibility_public', 'data_accessibility_proprietary',
            'secure_for_sensitive_data_handling', 'secure_independent_usage',
            'usability_via_GUI', 'usability_via_CLI', 'accessible_for_external_users',
            'support_available',
        ]}
        maturity['workflow_integration_list'] = ['dsgrid']
        self.teams = [{'organization': 'NLR', 'role': 'developer', 'contact': 'a@b.com'}]
        self.requirements = {
            'spatial': [{'name': 'Zonal WECC', 'extent': 'WECC', 'fidelity': 'balancing area',
                         'misc': {'note': 'provisional'}}],
        }

        e = Entity.objects.create(family='ifac', kind='catalog_model', name='ifac_model',
                                   created_by=self.admin_user)
        self.ev = EntityVersion.objects.create(
            entity=e, version=1, is_current=True,
            metadata={
                'name': 'ifac_model', 'display_name': 'IFAC Model', 'type': 'Capacity Expansion',
                'catalog_schema': 'ifac_catalog_model', 'schema_version': '1.0',
                'description': ['Paragraph one.'], 'use_cases': ['planning'],
                'prime_organization': 'NLR', 'maturity': maturity, 'teams': self.teams,
                'expected_scenarios': [{'name': 's1', 'description': 'd'}],
                'requirements': self.requirements,
                'authors': [{'first_name': 'A', 'last_name': 'Author', 'email': 'a@example.com',
                             'organization': 'NLR'}],
            },
        )
        self.item = CatalogItem.objects.create(
            entity=e, entity_version=self.ev, created_by=self.admin_user,
        )
        ct_entity = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.get_or_create(
            user=self.admin_user, content_type=ct_entity, object_id=e.pk,
            defaults={'role': self.admin_role},
        )
        self.edit_url = reverse('mycatalog_model_edit', kwargs={'pk': self.item.pk})

    def _base_post(self, **overrides):
        post = {
            'status': 'curated', 'note': '',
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
            # software_license and usability_via_GUI intentionally omitted -> False
        }
        post.update(overrides)
        return post

    def test_get_renders_nested_group_and_list_group_fields(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.edit_url)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('name="maturity.software_license"', html)
        # teams is a top-level list-of-objects field — editable as repeatable
        # rows (name="teams.<index>.<field>"), with an Add Row control and a
        # blank-row <template> for the client to clone.
        self.assertIn('name="teams.0.organization"', html)
        self.assertIn('metadata-list-group-add', html)
        self.assertIn('teams.__INDEX__.organization', html)
        # inputs/outputs are optional and unset on this fixture — the Add Row
        # control still renders (the field itself is never hidden), but with
        # zero existing rows.
        self.assertIn('name="inputs.__present__"', html)

    def test_post_updates_nested_group_field(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(self.edit_url, self._base_post(prime_organization='NLR Updated'))
        self.assertEqual(response.status_code, 302)
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.metadata['prime_organization'], 'NLR Updated')

    def test_post_checkbox_semantics_on_nested_group(self):
        self.client.force_login(self.admin_user)
        self.client.post(self.edit_url, self._base_post())
        self.ev.refresh_from_db()
        self.assertTrue(self.ev.metadata['maturity']['publication_history'])
        # Not submitted (unchecked in the browser) -> must become False, not stay True.
        self.assertFalse(self.ev.metadata['maturity']['software_license'])

    def test_post_edits_existing_list_group_row(self):
        self.client.force_login(self.admin_user)
        self.client.post(self.edit_url, self._base_post(**{
            'teams.__present__': '1',
            'teams.0.__row__': '1',
            'teams.0.organization': 'NLR', 'teams.0.role': 'lead', 'teams.0.contact': 'a@b.com',
        }))
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.metadata['teams'], [{'organization': 'NLR', 'role': 'lead', 'contact': 'a@b.com'}])

    def test_post_adds_list_group_row(self):
        self.client.force_login(self.admin_user)
        self.client.post(self.edit_url, self._base_post(**{
            'teams.__present__': '1',
            'teams.0.__row__': '1',
            'teams.0.organization': 'NLR', 'teams.0.role': 'developer', 'teams.0.contact': 'a@b.com',
            'teams.1.__row__': '1',
            'teams.1.organization': 'ANL', 'teams.1.role': 'reviewer', 'teams.1.contact': 'c@d.com',
        }))
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.metadata['teams'], [
            {'organization': 'NLR', 'role': 'developer', 'contact': 'a@b.com'},
            {'organization': 'ANL', 'role': 'reviewer', 'contact': 'c@d.com'},
        ])

    def test_post_removes_list_group_row(self):
        """Simulates a client-side Remove Row: the row's hidden __row__
        marker and fields are simply absent from the submission (removed
        from the DOM before submit), same as any disabled/omitted input."""
        self.client.force_login(self.admin_user)
        self.client.post(self.edit_url, self._base_post(**{'teams.__present__': '1'}))
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.metadata['teams'], [])

    def test_post_forged_row_marker_without_present_marker_is_ignored(self):
        """`__present__` absent entirely (a stripped/forged submission) must
        leave the field untouched, not be read as 'zero rows'."""
        self.client.force_login(self.admin_user)
        post = self._base_post()
        post.pop('teams.__present__', None)
        self.client.post(self.edit_url, post)
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.metadata['teams'], self.teams)

    def test_post_optional_unset_list_group_field_stays_unset(self):
        """`inputs`/`outputs` were never set on this fixture — submitting the
        form with zero rows for them (the normal case, since there's nothing
        to show) must not create a new `[]` key."""
        self.client.force_login(self.admin_user)
        self.client.post(self.edit_url, self._base_post(**{
            'inputs.__present__': '1', 'outputs.__present__': '1',
        }))
        self.ev.refresh_from_db()
        self.assertNotIn('inputs', self.ev.metadata)
        self.assertNotIn('outputs', self.ev.metadata)

    def test_get_renders_list_group_nested_inside_a_group(self):
        """requirements is a nested-model group whose own `spatial` field is
        a list of models (SpatialDimensions) — must still be editable rows,
        not fall back to a read-only summary."""
        self.client.force_login(self.admin_user)
        response = self.client.get(self.edit_url)
        html = response.content.decode()
        self.assertIn('name="requirements.spatial.0.name"', html)
        self.assertIn('name="requirements.spatial.0.extent"', html)
        self.assertIn('metadata-list-group-add', html)
        # spatial's own `misc: dict` sibling is one level deeper than
        # spatial itself (inside a row) — a plain dict has no fixed
        # sub-schema to cap, so it's still a fully editable dict_group
        # (key/value rows), not read-only.
        self.assertIn('name="requirements.spatial.0.misc.0.key"', html)
        self.assertIn('value="note"', html)
        self.assertIn('value="provisional"', html)
        # Nested-model/list-of-models recursion is unbounded (no depth
        # cap) — the only thing on this entire page that can still be
        # read-only is an actually self-referential schema, which none of
        # these schemas are. "edit via a new config submission" must not
        # appear anywhere on this page at all.
        self.assertNotIn('edit via a new config submission', html)

    def test_get_renders_deeply_nested_fields_under_inputs_and_outputs(self):
        """inputs/outputs -> general_data_description -> schema_info/
        temporal_dimensions/spatial_dimensions/examples -> (examples'
        own fields, including location: Model | str) are 3-4 levels deep
        and must all be editable, not depth-capped read-only — this is
        the exact case reported: 'inputs, outputs' fields stuck read-only."""
        self.ev.metadata['inputs'] = [{
            'general_data_description': {
                'name': 'Load Forecast', 'description': 'd', 'priority': 'High',
                'private': True, 'category': 'c', 'provider': 'p',
                'schema_info': {'format': 'csv', 'fields': ['a', 'b']},
                'temporal_dimensions': {'name': 'Hourly', 'extent': '2025', 'resolution': 'hourly'},
                'spatial_dimensions': {'name': 'Zonal', 'extent': 'WECC', 'fidelity': 'zonal'},
                'examples': [{'name': 'ex1', 'version': '1.0', 'location': '/x/y'}],
            },
            'misc': {'note': 'x'},
        }]
        self.ev.save(update_fields=['metadata'])

        self.client.force_login(self.admin_user)
        response = self.client.get(self.edit_url)
        html = response.content.decode()
        base = 'inputs.0.general_data_description'
        # schema_info/temporal_dimensions/spatial_dimensions (depth 3): groups, not readonly.
        self.assertIn(f'name="{base}.schema_info.format"', html)
        self.assertIn(f'name="{base}.temporal_dimensions.extent"', html)
        self.assertIn(f'name="{base}.spatial_dimensions.extent"', html)
        # private: bool | None -> checkbox, not a plain text input.
        self.assertIn(f'name="{base}.private"', html)
        private_field_div = html[html.rfind('<div class="mb-3">', 0, html.find(f'name="{base}.private"')):]
        self.assertIn('type="checkbox"', private_field_div[:300])
        # examples (depth 3, list-of-models) and its own location field
        # (depth 4, the ambiguous `CatalogDatasetSchema | str`-shaped union)
        # are both editable.
        self.assertIn(f'name="{base}.examples.0.name"', html)
        self.assertIn(f'name="{base}.examples.0.location"', html)
        self.assertNotIn('edit via a new config submission', html)

    def test_post_edits_deeply_nested_location_field_under_examples(self):
        """Regression test for the real bug this surfaced: rebuilding a
        submitted list_group row from scratch with value=None always
        picked the wrong branch of location's `Model | str` union,
        producing POST keys that didn't match what was rendered, so the
        field was silently dropped and the save failed schema validation
        with 'location: Field required'."""
        self.ev.metadata['inputs'] = [{
            'general_data_description': {
                'name': 'Load Forecast', 'description': 'd', 'priority': 'High',
                'category': 'c', 'provider': 'p',
                'examples': [{'name': 'ex1', 'version': '1.0', 'location': '/x/y'}],
            },
        }]
        self.ev.save(update_fields=['metadata'])

        self.client.force_login(self.admin_user)
        base = 'inputs.0.general_data_description'
        response = self.client.post(self.edit_url, self._base_post(**{
            'inputs.__present__': '1',
            'inputs.0.__row__': '1',
            f'{base}.name': 'Load Forecast', f'{base}.description': 'd',
            f'{base}.priority': 'High', f'{base}.category': 'c', f'{base}.provider': 'p',
            f'{base}.examples.__present__': '1',
            f'{base}.examples.0.__row__': '1',
            f'{base}.examples.0.name': 'ex1', f'{base}.examples.0.version': '1.0',
            f'{base}.examples.0.location': '/x/y/updated',
        }))
        self.assertEqual(response.status_code, 302, response.content.decode()[:2000])
        self.ev.refresh_from_db()
        self.assertEqual(
            self.ev.metadata['inputs'][0]['general_data_description']['examples'][0]['location'],
            '/x/y/updated',
        )

    def test_post_edits_dict_group_nested_inside_a_row(self):
        self.client.force_login(self.admin_user)
        self.client.post(self.edit_url, self._base_post(**{
            'requirements.spatial.__present__': '1',
            'requirements.spatial.0.__row__': '1',
            'requirements.spatial.0.name': 'Zonal WECC',
            'requirements.spatial.0.extent': 'WECC',
            'requirements.spatial.0.fidelity': 'balancing area',
            'requirements.spatial.0.misc.__present__': '1',
            'requirements.spatial.0.misc.0.__row__': '1',
            'requirements.spatial.0.misc.0.key': 'note',
            'requirements.spatial.0.misc.0.__editable__': '1',
            'requirements.spatial.0.misc.0.value': 'finalized',
        }))
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.metadata['requirements']['spatial'][0]['misc'], {'note': 'finalized'})

    def test_post_edits_list_group_row_nested_inside_a_group(self):
        self.client.force_login(self.admin_user)
        self.client.post(self.edit_url, self._base_post(**{
            'requirements.spatial.__present__': '1',
            'requirements.spatial.0.__row__': '1',
            'requirements.spatial.0.name': 'Zonal WECC',
            'requirements.spatial.0.extent': 'WECC Updated',
            'requirements.spatial.0.fidelity': 'balancing area',
        }))
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.metadata['requirements']['spatial'][0]['extent'], 'WECC Updated')

    def test_post_adds_list_group_row_nested_inside_a_group(self):
        self.client.force_login(self.admin_user)
        self.client.post(self.edit_url, self._base_post(**{
            'requirements.spatial.__present__': '1',
            'requirements.spatial.0.__row__': '1',
            'requirements.spatial.0.name': 'Zonal WECC',
            'requirements.spatial.0.extent': 'WECC',
            'requirements.spatial.0.fidelity': 'balancing area',
            'requirements.spatial.1.__row__': '1',
            'requirements.spatial.1.name': 'Nodal ERCOT',
            'requirements.spatial.1.extent': 'ERCOT',
            'requirements.spatial.1.fidelity': 'nodal',
        }))
        self.ev.refresh_from_db()
        self.assertEqual(len(self.ev.metadata['requirements']['spatial']), 2)
        self.assertEqual(self.ev.metadata['requirements']['spatial'][1]['extent'], 'ERCOT')

    def test_post_removes_list_group_row_nested_inside_a_group(self):
        self.client.force_login(self.admin_user)
        self.client.post(self.edit_url, self._base_post(**{'requirements.spatial.__present__': '1'}))
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.metadata['requirements']['spatial'], [])

    def test_post_rejected_when_family_has_no_registered_schema(self):
        self.ev.entity.family = 'nonexistent_family'
        self.ev.entity.save(update_fields=['family'])
        self.client.force_login(self.admin_user)
        response = self.client.post(self.edit_url, self._base_post())
        self.assertEqual(response.status_code, 200)
        self.assertIn('No schema is registered', response.content.decode())
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.metadata['prime_organization'], 'NLR')  # unchanged
