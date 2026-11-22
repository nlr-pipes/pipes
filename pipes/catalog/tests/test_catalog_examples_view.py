# pipes/catalog/tests/test_catalog_examples_view.py
from django.test import TestCase
from django.urls import reverse

from pipes.catalog.models import CatalogItem
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)
from pipes.family.models import Family


def _gdd(examples, **overrides):
    base = {'name': 'Load Forecast Data', 'description': 'd', 'priority': 'Minimum Viable Dataset',
            'category': 'Load', 'provider': 'Utility', 'private': False, 'NDA': False, 'examples': examples}
    base.update(overrides)
    return base


def ifac_metadata(name, type_val='Capacity Expansion', inputs=None, outputs=None):
    return {'name': name, 'type': type_val, 'inputs': inputs or [], 'outputs': outputs or []}


def make_ifac_tool(catalog, name, status='version_curated', approved_public=True, pending=None,
                   group=None, archived=False, **kw):
    """A catalog_model copy in `catalog` whose live (or pending, when status
    is not version_curated) metadata is IFAC metadata."""
    Family.objects.get_or_create(
        name='ifac', defaults={'display_name': 'IFAC', 'version': '0.1.0',
                                'validator': 'pipes.family.contrib.ifac.validators.IfacValidator'},
    )
    metadata = ifac_metadata(name, **kw)
    entity = make_master(name, family='ifac', metadata=metadata)
    live = metadata if status != 'curation_required' else None
    return make_catalog_item(
        catalog, entity, status, live=live,
        pending=pending if pending is not None else (None if live else metadata),
        approved_public=approved_public, group=group, archived=archived,
    )


def make_public_catalog(name='Public'):
    return make_catalog(name, is_public=True)


def example(name, **extra):
    return {'name': name, 'version': '1.0', 'location': 'https://x/y.csv', **extra}


class CatalogExamplesViewTest(TestCase):
    def setUp(self):
        make_roles()
        self.user = make_user('u1')

    def rows(self, catalog, query=''):
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]) + query)
        self.assertEqual(response.status_code, 200)
        return response, [r['name'] for r in response.context['rows']]

    def test_anonymous_sees_examples_from_approved_public_model_only(self):
        catalog = make_public_catalog()
        make_ifac_tool(catalog, 'pub_tool', inputs=[{'general_data_description': _gdd([example('ex_pub')])}])
        make_ifac_tool(catalog, 'unapproved_tool', approved_public=False,
                       inputs=[{'general_data_description': _gdd([example('ex_priv')])}])
        _, names = self.rows(catalog)
        self.assertIn('ex_pub', names)
        self.assertNotIn('ex_priv', names)

    def test_bound_authenticated_user_sees_live_examples_in_private_catalog(self):
        catalog = make_catalog('Priv', is_public=False)
        bind(self.user, catalog, 'Viewer')
        make_ifac_tool(catalog, 'bound_tool', approved_public=False,
                       inputs=[{'general_data_description': _gdd([example('ex_live')])}])
        self.client.force_login(self.user)
        _, names = self.rows(catalog)
        self.assertIn('ex_live', names)

    def test_unbound_authenticated_user_sees_live_example_in_public_catalog(self):
        catalog = make_public_catalog('Open')
        make_ifac_tool(catalog, 'open_tool', approved_public=False,
                       inputs=[{'general_data_description': _gdd([example('ex_open')])}])
        self.client.force_login(self.user)
        _, names = self.rows(catalog)
        self.assertEqual(names, ['ex_open'])

    def test_examples_ignore_pending_and_archived(self):
        catalog = make_public_catalog()
        live_gdd = [{'general_data_description': _gdd([example('ex_live')])}]
        pending = ifac_metadata('t', inputs=[{'general_data_description': _gdd([example('ex_pending')])}])
        make_ifac_tool(catalog, 'with_pending', status='in_curation', pending=pending, inputs=live_gdd)
        make_ifac_tool(catalog, 'pending_only', status='curation_required',
                       inputs=[{'general_data_description': _gdd([example('ex_pending_only')])}])
        make_ifac_tool(catalog, 'archived_tool', archived=True,
                       inputs=[{'general_data_description': _gdd([example('ex_archived')])}])
        for login in (None, self.user):
            if login:
                self.client.force_login(login)
            response, names = self.rows(catalog)
            self.assertEqual(names, ['ex_live'])
            self.assertNotContains(response, 'ex_pending')
            self.assertNotContains(response, 'ex_archived')

    def test_status_only_item_contributes_no_rows_even_for_bound_viewer(self):
        catalog = make_catalog('Priv', is_public=False)
        bind(self.user, catalog, 'Viewer')
        make_ifac_tool(catalog, 'pending_only', status='curation_required',
                       inputs=[{'general_data_description': _gdd([example('ex_hidden')])}])
        self.client.force_login(self.user)
        self.assertEqual(self.rows(catalog)[1], [])

    def test_examples_only_this_catalog(self):
        catalog_a = make_public_catalog('A')
        catalog_b = make_public_catalog('B')
        make_ifac_tool(catalog_a, 'tool_a', inputs=[{'general_data_description': _gdd([example('ex_a')])}])
        make_ifac_tool(catalog_b, 'tool_b', inputs=[{'general_data_description': _gdd([example('ex_b')])}])
        self.assertEqual(self.rows(catalog_a)[1], ['ex_a'])
        self.assertEqual(self.rows(catalog_b)[1], ['ex_b'])

    def test_item_not_in_this_catalog_contributes_no_rows(self):
        other = make_public_catalog('Other')
        make_ifac_tool(other, 'other_tool', inputs=[{'general_data_description': _gdd([example('ex_other')])}])
        empty = make_public_catalog('Empty')
        self.assertEqual(self.rows(empty)[1], [])

    def test_same_model_in_two_catalogs_uses_each_catalogs_own_live_copy(self):
        a, b = make_public_catalog('A'), make_public_catalog('B')
        entity = make_master('shared', family='ifac', metadata=ifac_metadata('shared'))
        Family.objects.get_or_create(name='ifac', defaults={
            'display_name': 'IFAC', 'version': '0.1.0',
            'validator': 'pipes.family.contrib.ifac.validators.IfacValidator'})
        for catalog, ex in ((a, 'ex_in_a'), (b, 'ex_in_b')):
            meta = ifac_metadata('shared', inputs=[{'general_data_description': _gdd([example(ex)])}])
            make_catalog_item(catalog, entity, 'version_curated', live=meta, approved_public=True)
        self.assertEqual(self.rows(a)[1], ['ex_in_a'])
        self.assertEqual(self.rows(b)[1], ['ex_in_b'])

    def test_default_family_model_contributes_zero_rows_without_error(self):
        catalog = make_public_catalog()
        entity = make_master('default_tool')
        make_catalog_item(catalog, entity, 'version_curated', approved_public=True)
        response, names = self.rows(catalog)
        self.assertEqual(names, [])
        self.assertEqual(response.context['rows'], [])

    def test_direction_filter(self):
        catalog = make_public_catalog()
        make_ifac_tool(
            catalog, 't1', inputs=[{'general_data_description': _gdd([example('ex_in')])}],
            outputs=[{'general_data_description': _gdd([example('ex_out')])}])
        self.assertEqual(self.rows(catalog, '?direction=output')[1], ['ex_out'])

    def test_q_search_matches_example_name(self):
        catalog = make_public_catalog()
        make_ifac_tool(catalog, 't2', inputs=[{'general_data_description': _gdd(
            [example('solar_profile'), example('load_forecast')])}])
        self.assertEqual(self.rows(catalog, '?q=solar')[1], ['solar_profile'])

    def test_q_search_never_matches_pending_content(self):
        catalog = make_public_catalog()
        pending = ifac_metadata('t', inputs=[{'general_data_description': _gdd([example('pendingword')])}])
        make_ifac_tool(catalog, 't', status='in_curation', pending=pending,
                       inputs=[{'general_data_description': _gdd([example('livething')])}])
        self.assertEqual(self.rows(catalog, '?q=pendingword')[1], [])
        self.assertEqual(self.rows(catalog, '?q=livething')[1], ['livething'])

    def test_model_type_and_group_filters_and_options(self):
        catalog = make_public_catalog()
        group = make_group(catalog, 'Cost Models')
        make_ifac_tool(catalog, 't3', type_val='Production Cost', group=group,
                       inputs=[{'general_data_description': _gdd([example('ex_grouped')])}])
        response, _ = self.rows(catalog)
        self.assertIn('Production Cost', response.context['model_type_options'])
        self.assertIn({'value': str(group.pk), 'label': 'Cost Models'}, response.context['group_options'])
        self.assertEqual(self.rows(catalog, f'?group={group.pk}')[1], ['ex_grouped'])
        self.assertEqual(self.rows(catalog, '?group=ungrouped')[1], [])

    def test_ungrouped_items_get_ungrouped_facet(self):
        catalog = make_public_catalog()
        group = make_group(catalog, 'G')
        make_ifac_tool(catalog, 'ungrouped_tool',
                       inputs=[{'general_data_description': _gdd([example('ex_ung')])}])
        response, _ = self.rows(catalog)
        self.assertIn({'value': 'ungrouped', 'label': 'Other Items'}, response.context['group_options'])
        self.assertEqual(self.rows(catalog, '?group=ungrouped')[1], ['ex_ung'])
        self.assertEqual(self.rows(catalog, f'?group={group.pk}')[1], [])

    def test_every_live_row_is_detail_viewable_and_links_to_item_page(self):
        catalog = make_public_catalog()
        item = make_ifac_tool(catalog, 'linked_tool',
                              inputs=[{'general_data_description': _gdd([example('ex_linked')])}])
        response, _ = self.rows(catalog)
        row = response.context['rows'][0]
        self.assertTrue(row['detail_viewable'])
        self.assertContains(response, reverse('mycatalog_model_detail', args=[item.pk]))

    def test_anonymous_sees_private_and_nda_flagged_examples_on_approved_model(self):
        inherited = example('ex_gdd_flags')
        overridden = example('ex_own_flags', private=True, NDA=True)
        catalog = make_public_catalog()
        make_ifac_tool(
            catalog, 'flagged_tool',
            inputs=[{'general_data_description': _gdd([inherited], private=True, NDA=True)}],
            outputs=[{'general_data_description': _gdd([overridden])}])
        response, _ = self.rows(catalog)
        rows = {r['name']: r for r in response.context['rows']}
        for name in ('ex_gdd_flags', 'ex_own_flags'):
            self.assertIs(rows[name]['private'], True)
            self.assertIs(rows[name]['NDA'], True)

    def test_private_and_nda_tri_state_filters(self):
        catalog = make_public_catalog()
        make_ifac_tool(catalog, 't', inputs=[{'general_data_description': _gdd(
            [example('ex_priv', private=True), example('ex_open')])}])
        self.assertEqual(self.rows(catalog, '?private=yes')[1], ['ex_priv'])
        self.assertEqual(self.rows(catalog, '?private=no')[1], ['ex_open'])

    def test_stale_non_string_facet_values_do_not_500(self):
        good = example('ex_good')
        stale = example('ex_stale', category=['Load', 'Solar'], provider=42)
        catalog = make_public_catalog()
        make_ifac_tool(catalog, 'good_tool', inputs=[{'general_data_description': _gdd([good])}])
        make_ifac_tool(catalog, 'stale_tool', type_val=['Capacity Expansion'],
                       inputs=[{'general_data_description': _gdd([stale])}])
        response, _ = self.rows(catalog)
        self.assertEqual(response.context['category_options'], ['Load'])
        self.assertEqual(response.context['provider_options'], ['Utility'])
        self.assertEqual(response.context['model_type_options'], ['Capacity Expansion'])
        response, names = self.rows(
            catalog, '?category=Load&provider=Utility&model_type=Capacity+Expansion')
        self.assertEqual(names, ['ex_good'])

    def test_invisible_catalog_404s(self):
        catalog = make_catalog('Hidden', is_public=False)
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertEqual(response.status_code, 404)


class CatalogExamplesEntryPointTests(TestCase):
    def test_examples_link_on_manage_page(self):
        make_roles()
        admin = make_user('manage_admin')
        catalog = make_catalog('Linked', is_public=False, admin=admin)
        self.client.force_login(admin)
        response = self.client.get(reverse('catalog_detail', args=[catalog.pk]))
        self.assertContains(response, reverse('catalog_examples', args=[catalog.pk]))

    def test_examples_link_on_public_browse_page_for_anonymous(self):
        catalog = make_catalog('Browseable', is_public=True)
        response = self.client.get(reverse('catalog_browse', args=[catalog.pk]))
        self.assertContains(response, reverse('catalog_examples', args=[catalog.pk]))


class CatalogExamplesRowDetailTests(TestCase):
    def setUp(self):
        make_roles()

    def test_link_location_renders_as_anchor(self):
        example = {'name': 'ex_link', 'version': '1.0',
                   'location': 'https://oedi-data-lake.s3.amazonaws.com/ATB/electricity/csv/2024/v3.0.0/ATBe.csv'}
        catalog = make_public_catalog()
        make_ifac_tool(catalog, 't_link', inputs=[{'general_data_description': _gdd([example])}])
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertContains(
            response,
            '<a href="https://oedi-data-lake.s3.amazonaws.com/ATB/electricity/csv/2024/v3.0.0/ATBe.csv"',
        )

    def test_plain_string_location_does_not_render_as_anchor(self):
        example = {'name': 'ex_string', 'version': '1.0', 'location': 'shared drive, folder 3'}
        catalog = make_public_catalog()
        make_ifac_tool(catalog, 't_string', inputs=[{'general_data_description': _gdd([example])}])
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertContains(response, 'shared drive, folder 3')
        self.assertNotContains(response, '<a href="shared drive, folder 3"')

    def test_expanded_section_shows_extra_fields(self):
        example = {
            'name': 'ex_full', 'version': '1.0', 'location': 'https://x/y.csv',
            'description': 'A full description.', 'data_format': 'CSV',
            'resource_url': 'https://x/resource', 'model_years': [2030, 2040],
            'weather_years': [2012], 'units': ['MW'], 'scenarios': ['high_solar'],
        }
        catalog = make_public_catalog()
        make_ifac_tool(catalog, 't_full', inputs=[{'general_data_description': _gdd([example])}])
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertContains(response, 'A full description.')
        self.assertContains(response, 'CSV')
        self.assertContains(response, '<a href="https://x/resource"')
        self.assertContains(response, '2030')
        self.assertContains(response, 'high_solar')

    def test_row_click_handler_guards_against_clicks_on_any_link(self):
        """Final-review fix (Important #2): a per-link @click.stop can't cover
        the Location column's link, since that one comes from the nested_value
        filter's own output, not markup this template controls. The row's own
        click handler must instead ignore any click that lands on an <a>
        (e.g. via `$event.target.closest('a')`), which covers the Model link,
        the Location link, and any future link in the row uniformly."""
        example = {'name': 'ex_guard', 'version': '1.0', 'location': 'https://x/y.csv'}
        catalog = make_public_catalog()
        make_ifac_tool(catalog, 't_guard', inputs=[{'general_data_description': _gdd([example])}])
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        content = response.content.decode()
        tr_pos = content.index('@click=')
        tr_tag_end = content.index('>', tr_pos)
        self.assertIn("closest('a')", content[tr_pos:tr_tag_end])

    def test_expanded_row_shares_alpine_scope_with_its_toggle_row(self):
        """Final-review fix (Critical #1): the x-show="open" row must live
        inside the same x-data scope as the row whose click sets `open` — a
        sibling <tr> is not a descendant of that row's x-data and would never
        actually be shown/hidden by Alpine. Checked structurally: the nearest
        preceding `<tbody x-data` must not have a `</tbody>` between it and
        the x-show row."""
        example = {'name': 'ex_scope', 'version': '1.0', 'location': 'https://x/y.csv'}
        catalog = make_public_catalog()
        make_ifac_tool(catalog, 't_scope', inputs=[{'general_data_description': _gdd([example])}])
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        content = response.content.decode()
        show_pos = content.index('x-show="open"')
        tbody_pos = content.rindex('<tbody x-data', 0, show_pos)
        closing_tbody_between = content.find('</tbody>', tbody_pos, show_pos)
        self.assertEqual(
            closing_tbody_between, -1,
            'x-show row is not inside the same <tbody x-data> as its toggle row',
        )

    def test_expanded_section_skips_empty_fields(self):
        """Review Focus: an all-empty extra-field set renders nothing extra,
        not a wall of placeholders. Checks all 7 possible extra-field labels,
        not just two (final-review Minor #4)."""
        example = {'name': 'ex_bare', 'version': '1.0', 'location': 'https://x/y.csv'}
        catalog = make_public_catalog()
        make_ifac_tool(catalog, 't_bare', inputs=[{'general_data_description': _gdd([example])}])
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertEqual(response.status_code, 200)
        for label in (
            'Description:', 'Data Format:', 'Resource Url:',
            'Model Years:', 'Weather Years:', 'Units:', 'Scenarios:',
            'Schema Info', 'Temporal Info', 'Spatial Info',
            'Sensitivities', 'Relevant Links', 'Previous Version', 'Hash Value',
        ):
            self.assertNotContains(response, label)

    def test_expanded_section_shows_remaining_schema_fields_generically(self):
        """Bug fix: schema_info/temporal_info/spatial_info/sensitivities/
        relevant_links/previous_version/hash_value were silently dropped by
        the first row-detail implementation — they must now render via the
        generic extra_fields mechanism."""
        example = {
            'name': 'ex_extra', 'version': '1.0', 'location': 'https://x/y.csv',
            'previous_version': '0.9', 'hash_value': 'abc123',
            'schema_info': {'format_version': '2.0'},
            'temporal_info': {'extent': '2026-2050', 'fidelity': 'annual'},
            'spatial_info': {'extent': 'CONUS', 'fidelity': 'balancing area'},
            'sensitivities': ['high_load'],
        }
        catalog = make_public_catalog()
        make_ifac_tool(catalog, 't_extra', inputs=[{'general_data_description': _gdd([example])}])
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertContains(response, 'Previous Version')
        self.assertContains(response, '0.9')
        self.assertContains(response, 'Hash Value')
        self.assertContains(response, 'abc123')
        self.assertContains(response, 'Schema Info')
        self.assertContains(response, 'Format Version')
        self.assertContains(response, '2.0')
        self.assertContains(response, 'Temporal Info')
        self.assertContains(response, '2026-2050')
        self.assertContains(response, 'Spatial Info')
        self.assertContains(response, 'CONUS')
        self.assertContains(response, 'Sensitivities')
        self.assertContains(response, 'high_load')
