# pipes/catalog/tests/test_catalog_examples_view.py
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogItem
from pipes.domain.models import Entity, EntityVersion
from pipes.family.models import Family


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def _gdd(examples, **overrides):
    base = {'name': 'Load Forecast Data', 'description': 'd', 'priority': 'Minimum Viable Dataset',
            'category': 'Load', 'provider': 'Utility', 'private': False, 'NDA': False, 'examples': examples}
    base.update(overrides)
    return base


def make_ifac_tool(name, user=None, type_val='Capacity Expansion', inputs=None, outputs=None, family='ifac'):
    Family.objects.get_or_create(
        name='ifac', defaults={'display_name': 'IFAC', 'version': '0.1.0',
                                'validator': 'pipes.family.contrib.ifac.validators.IfacValidator'},
    )
    e = Entity.objects.create(family=family, kind='catalog_model', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'type': type_val, 'inputs': inputs or [], 'outputs': outputs or []},
    )
    item = CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user)
    return e, ev, item


def make_public_catalog(items, approve=True):
    cat = Catalog.objects.create(name='Public', is_public=True)
    cat.items.set(items)
    for item in items:
        CatalogCurationItem.objects.update_or_create(
            catalog=cat, item=item, defaults={'status': CatalogCurationItem.Status.CURATED},
        )
        if approve:
            CatalogItem.objects.filter(pk=item.pk).update(approved_public=True)
    return cat


class CatalogExamplesViewTest(TestCase):
    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_anonymous_sees_examples_from_approved_public_model_only(self):
        example = {'name': 'ex_pub', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, pub_item = make_ifac_tool('pub_tool', inputs=[{'general_data_description': _gdd([example])}])
        catalog = make_public_catalog([pub_item])

        example2 = {'name': 'ex_priv', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, unapproved_item = make_ifac_tool('unapproved_tool', inputs=[{'general_data_description': _gdd([example2])}])
        catalog.items.add(unapproved_item)
        CatalogCurationItem.objects.update_or_create(
            catalog=catalog, item=unapproved_item, defaults={'status': CatalogCurationItem.Status.CURATED},
        )  # curated but NOT approved_public

        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        names = [r['name'] for r in response.context['rows']]
        self.assertIn('ex_pub', names)
        self.assertNotIn('ex_priv', names)

    def test_bound_authenticated_user_sees_uncurated_examples(self):
        example = {'name': 'ex_uncurated', 'version': '1.0', 'location': 'https://x/y.csv'}
        entity, _, item = make_ifac_tool(
            'bound_tool', user=self.user, inputs=[{'general_data_description': _gdd([example])}],
        )
        catalog = Catalog.objects.create(name='Priv', is_public=False)
        catalog.items.add(item)  # auto-seeds UNCURATED CatalogCurationItem
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(user=self.user, content_type=ct, object_id=entity.pk, role=self.admin_role)
        # A Catalog-level binding is required to pass the page's
        # get_visible_catalogs gate at all (Entity bindings don't count there).
        UserResourceBinding.objects.create(
            user=self.user, content_type=ContentType.objects.get_for_model(Catalog),
            object_id=catalog.pk, role=self.admin_role,
        )

        self.client.force_login(self.user)
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        names = [r['name'] for r in response.context['rows']]
        self.assertIn('ex_uncurated', names)

    def test_unbound_authenticated_user_does_not_see_uncurated_examples_in_public_catalog(self):
        example = {'name': 'ex_hidden', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, item = make_ifac_tool('open_tool', inputs=[{'general_data_description': _gdd([example])}])
        catalog = Catalog.objects.create(name='Open', is_public=True)
        catalog.items.add(item)  # uncurated by default

        self.client.force_login(self.user)
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        names = [r['name'] for r in response.context['rows']]
        self.assertNotIn('ex_hidden', names)

    def test_item_not_in_this_catalog_contributes_no_rows(self):
        example = {'name': 'ex_other_catalog', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, item = make_ifac_tool('other_tool', inputs=[{'general_data_description': _gdd([example])}])
        make_public_catalog([item])  # visible, but in a DIFFERENT catalog
        empty_catalog = Catalog.objects.create(name='Empty', is_public=True)

        response = self.client.get(reverse('catalog_examples', args=[empty_catalog.pk]))
        self.assertEqual(response.context['rows'], [])

    def test_default_family_model_contributes_zero_rows_without_error(self):
        """Review Focus: a family with no registered extractor must not break the page."""
        e = Entity.objects.create(family='default', kind='catalog_model', name='default_tool')
        ev = EntityVersion.objects.create(
            entity=e, version=1, is_current=True,
            metadata={'name': 'default_tool', 'type': 'Capacity Expansion'},
        )
        item = CatalogItem.objects.create(entity=e, entity_version=ev)
        catalog = make_public_catalog([item])

        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['rows'], [])

    def test_direction_filter(self):
        in_ex = {'name': 'ex_in', 'version': '1.0', 'location': 'https://x/y.csv'}
        out_ex = {'name': 'ex_out', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, item = make_ifac_tool(
            't1', inputs=[{'general_data_description': _gdd([in_ex])}],
            outputs=[{'general_data_description': _gdd([out_ex])}],
        )
        catalog = make_public_catalog([item])

        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]) + '?direction=output')
        names = [r['name'] for r in response.context['rows']]
        self.assertEqual(names, ['ex_out'])

    def test_q_search_matches_example_name(self):
        ex1 = {'name': 'solar_profile', 'version': '1.0', 'location': 'https://x/y.csv'}
        ex2 = {'name': 'load_forecast', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, item = make_ifac_tool('t2', inputs=[{'general_data_description': _gdd([ex1, ex2])}])
        catalog = make_public_catalog([item])

        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]) + '?q=solar')
        names = [r['name'] for r in response.context['rows']]
        self.assertEqual(names, ['solar_profile'])

    def test_model_type_and_group_filters_and_options(self):
        ex = {'name': 'ex_grouped', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, item = make_ifac_tool(
            't3', type_val='Production Cost', inputs=[{'general_data_description': _gdd([ex])}],
        )
        catalog = make_public_catalog([item])
        group = CatalogGroup.objects.create(catalog=catalog, name='Cost Models')
        group.items.add(item)

        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertIn('Production Cost', response.context['model_type_options'])
        self.assertIn({'value': str(group.pk), 'label': 'Cost Models'}, response.context['group_options'])

        response = self.client.get(
            reverse('catalog_examples', args=[catalog.pk]) + f'?group={group.pk}',
        )
        self.assertEqual([r['name'] for r in response.context['rows']], ['ex_grouped'])

        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]) + '?group=ungrouped')
        self.assertEqual(response.context['rows'], [])

    def test_uncurated_but_bound_visible_row_is_not_detail_linked_for_non_curator(self):
        """Review Focus: Inventory-style visibility can surface an item a
        plain Contributor can see but not open — the row must not link."""
        example = {'name': 'ex_gated', 'version': '1.0', 'location': 'https://x/y.csv'}
        contributor_role = make_role('Contributor', 2)
        contributor = User.objects.create_user(username='contrib', password='pass')
        entity, _, item = make_ifac_tool(
            'gated_tool', user=contributor, inputs=[{'general_data_description': _gdd([example])}],
        )
        catalog = Catalog.objects.create(name='Gated', is_public=False)
        catalog.items.add(item)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=contributor, content_type=ct, object_id=entity.pk, role=contributor_role,
        )
        # Catalog-level access is needed just to load the page (get_visible_catalogs
        # gate); kept at Contributor so the role stays too low to open the detail page.
        UserResourceBinding.objects.create(
            user=contributor, content_type=ContentType.objects.get_for_model(Catalog),
            object_id=catalog.pk, role=contributor_role,
        )

        self.client.force_login(contributor)
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        row = next(r for r in response.context['rows'] if r['name'] == 'ex_gated')
        self.assertFalse(row['detail_viewable'])
        detail_url = reverse('mycatalog_model_detail', args=[item.pk])
        self.assertNotContains(response, f'href="{detail_url}"')

    def test_item_curated_elsewhere_but_uncurated_here_hidden_from_anonymous(self):
        """Curation is per-catalog: an item curated + approved_public in
        catalog A must not surface its examples on public catalog B's page,
        where it is only an uncurated member."""
        example = {'name': 'ex_cross_catalog', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, item = make_ifac_tool('cross_tool', inputs=[{'general_data_description': _gdd([example])}])
        make_public_catalog([item])  # catalog A: curated + approved_public
        catalog_b = Catalog.objects.create(name='Public B', is_public=True)
        catalog_b.items.add(item)  # auto-seeds UNCURATED in B

        response = self.client.get(reverse('catalog_examples', args=[catalog_b.pk]))
        self.assertEqual(response.status_code, 200)
        names = [r['name'] for r in response.context['rows']]
        self.assertNotIn('ex_cross_catalog', names)

    def test_anonymous_approved_public_row_is_detail_viewable(self):
        example = {'name': 'ex_linked', 'version': '1.0', 'location': 'https://x/y.csv'}
        _, _, item = make_ifac_tool('linked_tool', inputs=[{'general_data_description': _gdd([example])}])
        catalog = make_public_catalog([item])

        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        row = next(r for r in response.context['rows'] if r['name'] == 'ex_linked')
        self.assertTrue(row['detail_viewable'])

    def test_anonymous_sees_private_and_nda_flagged_examples_on_approved_model(self):
        """private/NDA describe the dataset, not a metadata-visibility
        restriction — the view must never gate on them."""
        inherited = {'name': 'ex_gdd_flags', 'version': '1.0', 'location': 'https://x/y.csv'}
        overridden = {'name': 'ex_own_flags', 'version': '1.0', 'location': 'https://x/y.csv',
                      'private': True, 'NDA': True}
        _, _, item = make_ifac_tool(
            'flagged_tool',
            inputs=[{'general_data_description': _gdd([inherited], private=True, NDA=True)}],
            outputs=[{'general_data_description': _gdd([overridden])}],
        )
        catalog = make_public_catalog([item])

        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        rows = {r['name']: r for r in response.context['rows']}
        self.assertIn('ex_gdd_flags', rows)
        self.assertIn('ex_own_flags', rows)
        for name in ('ex_gdd_flags', 'ex_own_flags'):
            self.assertIs(rows[name]['private'], True)
            self.assertIs(rows[name]['NDA'], True)

    def test_stale_non_string_facet_values_do_not_500(self):
        """A stale row with a list/number where a string is expected must not
        break facet-option building or facet filtering."""
        good = {'name': 'ex_good', 'version': '1.0', 'location': 'https://x/y.csv'}
        stale = {'name': 'ex_stale', 'version': '1.0', 'location': 'https://x/y.csv',
                 'category': ['Load', 'Solar'], 'provider': 42}
        _, _, good_item = make_ifac_tool('good_tool', inputs=[{'general_data_description': _gdd([good])}])
        _, _, stale_item = make_ifac_tool(
            'stale_tool', type_val=['Capacity Expansion'],
            inputs=[{'general_data_description': _gdd([stale])}],
        )
        catalog = make_public_catalog([good_item, stale_item])
        url = reverse('catalog_examples', args=[catalog.pk])

        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['category_options'], ['Load'])
        self.assertEqual(response.context['provider_options'], ['Utility'])
        self.assertEqual(response.context['model_type_options'], ['Capacity Expansion'])

        response = self.client.get(url + '?category=Load&provider=Utility&model_type=Capacity+Expansion')
        self.assertEqual(response.status_code, 200)
        self.assertEqual([r['name'] for r in response.context['rows']], ['ex_good'])

    def test_invisible_catalog_404s(self):
        catalog = Catalog.objects.create(name='Hidden', is_public=False)
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertEqual(response.status_code, 404)


class CatalogExamplesEntryPointTests(TestCase):
    def test_examples_link_on_manage_page(self):
        admin_role = make_role('Admin', 5)
        admin = User.objects.create_user(username='manage_admin', password='pass')
        catalog = Catalog.objects.create(name='Linked', is_public=False)
        ct = ContentType.objects.get_for_model(Catalog)
        UserResourceBinding.objects.create(user=admin, content_type=ct, object_id=catalog.pk, role=admin_role)
        self.client.force_login(admin)
        response = self.client.get(reverse('catalog_detail', args=[catalog.pk]))
        self.assertContains(response, reverse('catalog_examples', args=[catalog.pk]))

    def test_examples_link_on_public_browse_page_for_anonymous(self):
        catalog = Catalog.objects.create(name='Browseable', is_public=True)
        response = self.client.get(reverse('catalog_browse', args=[catalog.pk]))
        self.assertContains(response, reverse('catalog_examples', args=[catalog.pk]))


class CatalogExamplesRowDetailTests(TestCase):
    def test_link_location_renders_as_anchor(self):
        example = {'name': 'ex_link', 'version': '1.0',
                   'location': 'https://oedi-data-lake.s3.amazonaws.com/ATB/electricity/csv/2024/v3.0.0/ATBe.csv'}
        _, _, item = make_ifac_tool('t_link', inputs=[{'general_data_description': _gdd([example])}])
        catalog = make_public_catalog([item])
        response = self.client.get(reverse('catalog_examples', args=[catalog.pk]))
        self.assertContains(
            response,
            '<a href="https://oedi-data-lake.s3.amazonaws.com/ATB/electricity/csv/2024/v3.0.0/ATBe.csv"',
        )

    def test_plain_string_location_does_not_render_as_anchor(self):
        example = {'name': 'ex_string', 'version': '1.0', 'location': 'shared drive, folder 3'}
        _, _, item = make_ifac_tool('t_string', inputs=[{'general_data_description': _gdd([example])}])
        catalog = make_public_catalog([item])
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
        _, _, item = make_ifac_tool('t_full', inputs=[{'general_data_description': _gdd([example])}])
        catalog = make_public_catalog([item])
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
        _, _, item = make_ifac_tool('t_guard', inputs=[{'general_data_description': _gdd([example])}])
        catalog = make_public_catalog([item])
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
        _, _, item = make_ifac_tool('t_scope', inputs=[{'general_data_description': _gdd([example])}])
        catalog = make_public_catalog([item])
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
        _, _, item = make_ifac_tool('t_bare', inputs=[{'general_data_description': _gdd([example])}])
        catalog = make_public_catalog([item])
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
        _, _, item = make_ifac_tool('t_extra', inputs=[{'general_data_description': _gdd([example])}])
        catalog = make_public_catalog([item])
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
