"""Parity tests: ``build_view_sections`` reproduces ``reactflow/src/common/panelLogic.js:buildViewModel``."""

import json

from django.test import SimpleTestCase, TestCase

from pipes.domain.helpers.entity_form import build_entity_form_fields, fields_to_dicts
from pipes.domain.helpers.entity_view import (
    build_view_sections,
    entity_view_context,
    format_scalar,
    humanize_name,
    link_target,
)
from pipes.domain.models import Entity, EntityVersion
from pipes.family.contrib.default.schemas.model import ModelSchema


def f(name, label, widget, value, display=None, children=None, rows=None):
    """A descriptor shaped like ``entity_form.field_to_dict`` output."""
    return {
        'name': name,
        'label': label,
        'widget': widget,
        'value': value,
        'display': ('' if value is None else str(value)) if display is None else display,
        'required': False,
        'help': '',
        'children': children or [],
        'rows': rows or [],
    }


LONG_DESCRIPTION = 'Baseline scenario with a long description. ' * 60  # about 2,500 characters


def owner_group():
    return f('owner', 'Owner', 'group', None, children=[
        f('email', 'Email', 'text', 'jane.doe@example.gov'),
        f('first_name', 'First name', 'text', 'Jane'),
        f('last_name', 'Last name', 'text', 'Doe'),
    ])


def milestone_row(name, due):
    return [
        f('name', 'Name', 'text', name),
        f('due', 'Due', 'date', due, display=due),
        f('done', 'Done', 'checkbox', False, display=''),
        f('notes', 'Notes', 'text', None),
    ]


def milestones(count):
    return f('milestones', 'Milestones', 'rows', None, children=milestone_row(None, None),
             rows=[milestone_row(f'M{i}', '2026-01-01') for i in range(count)])


def section(view, key):
    return next(s for s in view['sections'] if s['key'] == key)


class FormatScalarTests(SimpleTestCase):
    def test_empty_values_are_a_dash(self):
        self.assertEqual(format_scalar(f('a', 'A', 'text', None)), '—')
        self.assertEqual(format_scalar(f('a', 'A', 'text', '')), '—')
        self.assertEqual(format_scalar({'widget': 'text'}), '—')
        self.assertEqual(format_scalar(None), '—')

    def test_values(self):
        self.assertEqual(format_scalar(f('a', 'A', 'text', 'hi')), 'hi')
        self.assertEqual(format_scalar(f('a', 'A', 'number', 0)), '0')
        self.assertEqual(format_scalar(f('a', 'A', 'number', 3.5, display='3.5')), '3.5')
        self.assertEqual(format_scalar({'widget': 'text', 'value': 12}), '12')
        self.assertEqual(format_scalar({'widget': 'text', 'value': 'raw', 'display': 'shown'}), 'shown')

    def test_select_is_a_scalar_overview_row_in_schema_order(self):
        self.assertEqual(format_scalar(f('s', 'S', 'select', 'RUNNING')), 'RUNNING')
        self.assertEqual(format_scalar(f('s', 'S', 'select', None)), '—')
        vm = build_view_sections([
            f('name', 'Name', 'text', 'T'),
            f('status', 'Status', 'select', 'RUNNING'),
            f('notes', 'Notes', 'text', 'n'),
        ])
        self.assertEqual(
            vm['overview'],
            [{'label': 'Name', 'text': 'T'}, {'label': 'Status', 'text': 'RUNNING'}, {'label': 'Notes', 'text': 'n'}],
        )
        self.assertEqual(vm['sections'], [])

    def test_checkbox(self):
        self.assertEqual(format_scalar(f('a', 'A', 'checkbox', True, display='')), 'Yes')
        self.assertEqual(format_scalar(f('a', 'A', 'checkbox', False, display='')), 'No')
        self.assertEqual(format_scalar(f('a', 'A', 'checkbox', None)), '—')

    def test_midnight_dates_collapse_to_the_date_and_other_values_stay_whole(self):
        self.assertEqual(format_scalar(f('a', 'A', 'date', '2025-01-15T00:00:00Z', display='')), '2025-01-15')
        self.assertEqual(format_scalar(f('a', 'A', 'date', '2025-01-15T00:00:00', display='')), '2025-01-15')
        self.assertEqual(format_scalar(f('a', 'A', 'date', '2025-01-15', display='')), '2025-01-15')
        self.assertEqual(
            format_scalar(f('a', 'A', 'date', '2025-01-15T10:30:00Z', display='')), '2025-01-15T10:30:00Z'
        )
        self.assertEqual(format_scalar(f('a', 'A', 'date', 'next spring', display='')), 'next spring')
        self.assertEqual(format_scalar(f('a', 'A', 'date', '2025-01-15 00:00', display='')), '2025-01-15')
        self.assertEqual(format_scalar(f('a', 'A', 'date', '2025-01-15T00:00:00+00:00', display='')), '2025-01-15')
        self.assertEqual(format_scalar(f('a', 'A', 'date', '2025-01-15T00:00:01Z', display='')), '2025-01-15T00:00:01Z')
        self.assertEqual(format_scalar(f('a', 'A', 'date', 'Jan 15, 2025 and later', display='')), 'Jan 15, 2025 and later')


class ReadableLabelTests(SimpleTestCase):
    """Every label is derived from the field NAME, whatever the schema title says."""

    def test_humanize_name(self):
        self.assertEqual(humanize_name('scheduled_start'), 'Scheduled start')
        self.assertEqual(humanize_name('scenario_mappings'), 'Scenario mappings')
        self.assertEqual(humanize_name('registration_author'), 'Registration author')
        self.assertEqual(humanize_name('name'), 'Name')
        self.assertEqual(humanize_name('already Fine_Case'), 'Already Fine Case')
        self.assertEqual(humanize_name(None, 'Fallback'), 'Fallback')
        self.assertEqual(humanize_name('', 'Fallback'), 'Fallback')

    def test_overview_rows_use_the_name_not_the_schema_title(self):
        view = build_view_sections([
            f('scheduled_start', 'scheduled_start', 'date', '2026-03-01'),
            f('previous_version', 'name of previous version of dataset path', 'text', 'v1'),
            f('modeling_team', 'Some Odd Title', 'text', 'Team A'),
        ])
        self.assertEqual([row['label'] for row in view['overview']], [
            'Scheduled start', 'Previous version', 'Modeling team',
        ])

    def test_section_pair_column_and_nested_pair_labels(self):
        group = f('registration_author', 'registration_author', 'group', None, children=[
            f('first_name', 'x', 'text', 'Jane'),
            f('home_address', 'x', 'group', None, children=[f('street_name', 'x', 'text', 'Main')]),
        ])
        cell = [f('scenario_name', 'x', 'text', 'Base'), f('scenario_tags', 'x', 'list', ['a'])]
        rows = f('scenario_mappings', 'x', 'rows', None, children=[f('scenario_name', 'x', 'text', None),
                                                                    f('scenario_tags', 'x', 'list', None)],
                 rows=[cell])
        nested = f('topology_rows', 'x', 'rows', None, children=[f('inner_group', 'x', 'group', None, children=[
            f('inner_field', 'x', 'text', None)])], rows=[[f('inner_group', 'x', 'group', None, children=[
                f('inner_field', 'x', 'text', 'v')])]])
        view = build_view_sections([group, rows, nested])
        owner = section(view, 'registration_author')
        self.assertEqual(owner['label'], 'Registration author')
        self.assertEqual(owner['pairs'], [
            {'label': 'First name', 'text': 'Jane'},
            {'label': 'Home address: Street name', 'text': 'Main'},
        ])
        table = section(view, 'scenario_mappings')
        self.assertEqual(table['label'], 'Scenario mappings')
        self.assertEqual(table['columns'], ['Scenario name', 'Scenario tags'])
        self.assertEqual(section(view, 'topology_rows')['rows'], [['Inner field: v']])

    def test_dict_keys_are_data_and_stay_as_stored(self):
        view = build_view_sections([f('requirements', 'x', 'dict', {'load_growth': 0.02})])
        self.assertEqual(section(view, 'requirements')['pairs'], [{'label': 'load_growth', 'text': '0.02'}])

    def test_a_descriptor_without_a_name_keeps_its_label(self):
        view = build_view_sections([{'label': 'Plain', 'widget': 'text', 'value': 'v'}])
        self.assertEqual(view['overview'], [{'label': 'Plain', 'text': 'v'}])


class ScalarTextTests(SimpleTestCase):
    def test_an_impossible_list_dict_or_bool_reads_naturally(self):
        self.assertEqual(format_scalar(f('a', 'A', 'text', ['x', 'y'], display="['x', 'y']")), 'x, y')
        self.assertEqual(format_scalar(f('a', 'A', 'text', {'k': 1, 'j': [2, 3]}, display="{'k': 1}")), 'k: 1, j: 2, 3')
        self.assertEqual(format_scalar(f('a', 'A', 'text', True, display='True')), 'Yes')
        self.assertEqual(format_scalar(f('a', 'A', 'number', False, display='False')), 'No')
        self.assertEqual(format_scalar(f('a', 'A', 'date', ['2025-01-01'], display='')), '2025-01-01')
        view = build_view_sections([f('a', 'A', 'text', [1, 2], display='[1, 2]')])
        self.assertNotIn('[', view['overview'][0]['text'])


class LinkTargetTests(SimpleTestCase):
    def test_http_and_https_urls_are_links(self):
        self.assertEqual(link_target('https://github.com/nrel/pipes'), 'https://github.com/nrel/pipes')
        self.assertEqual(link_target('http://example.com'), 'http://example.com')
        self.assertEqual(link_target('  https://example.com/a?b=1  '), 'https://example.com/a?b=1')

    def test_everything_else_is_not(self):
        for text in (
            'javascript:alert(1)', 'data:text/html,hi', 'ftp://example.com', '//example.com', 'example.com',
            'see https://example.com', 'https://example.com and more', 'https://', 'https://a.com\nb', '', '—',
            None, 5, ['https://example.com'],
        ):
            self.assertEqual(link_target(text), '', text)


class BuildViewSectionsTests(SimpleTestCase):
    def test_overview_holds_scalars_in_order_and_sections_the_rest(self):
        view = build_view_sections([
            f('name', 'Name', 'text', 'Grid Study'),
            f('description', 'Description', 'textarea', 'A study.'),
            f('budget', 'Budget', 'number', 0),
            f('active', 'Active', 'checkbox', True),
            f('start', 'Start', 'date', '2025-01-01T00:00:00Z', display='2025-01-01'),
            owner_group(),
            f('assumptions', 'Assumptions', 'list', ['a']),
        ])
        self.assertEqual(view['overview'], [
            {'label': 'Name', 'text': 'Grid Study'},
            {'label': 'Description', 'text': 'A study.'},
            {'label': 'Budget', 'text': '0'},
            {'label': 'Active', 'text': 'Yes'},
            {'label': 'Start', 'text': '2025-01-01'},
        ])
        self.assertEqual([s['key'] for s in view['sections']], ['owner', 'assumptions'])

    def test_group_is_complete_pairs_without_a_count_badge(self):
        owner = section(build_view_sections([owner_group()]), 'owner')
        self.assertEqual(owner['kind'], 'pairs')
        self.assertEqual(owner['label'], 'Owner')
        self.assertEqual(owner['pairs'], [
            {'label': 'Email', 'text': 'jane.doe@example.gov'},
            {'label': 'First name', 'text': 'Jane'},
            {'label': 'Last name', 'text': 'Doe'},
        ])
        self.assertEqual(owner['count'], 3)
        self.assertIs(owner['showCount'], False)
        self.assertIs(owner['collapsed'], False)

    def test_collections_show_a_count_badge(self):
        view = build_view_sections([
            f('l', 'L', 'list', ['a']),
            milestones(1),
            f('d', 'D', 'dict', {'k': 1}),
        ])
        for key in ('l', 'milestones', 'd'):
            self.assertIsNot(section(view, key).get('showCount'), False, key)

    def test_nested_groups_are_flattened_as_parent_child(self):
        nested = f('contact', 'Contact', 'group', None, children=[
            f('name', 'Name', 'text', 'Jo'),
            f('address', 'Address', 'group', None, children=[
                f('city', 'City', 'text', 'Golden'),
                f('zip', 'Zip', 'text', None),
            ]),
        ])
        self.assertEqual(section(build_view_sections([nested]), 'contact')['pairs'], [
            {'label': 'Name', 'text': 'Jo'},
            {'label': 'Address: City', 'text': 'Golden'},
            {'label': 'Address: Zip', 'text': '—'},
        ])

    def test_rows_become_a_table_with_full_text_and_no_truncation(self):
        template = [f('name', 'Name', 'text', None), f('description', 'Description', 'textarea', None)]
        scenarios = f('scenarios', 'Scenarios', 'rows', None, children=template, rows=[
            [f('name', 'Name', 'text', 'Baseline'), f('description', 'Description', 'textarea', LONG_DESCRIPTION)],
            [f('name', 'Name', 'text', 'High'), f('description', 'Description', 'textarea', None)],
        ])
        table = section(build_view_sections([scenarios]), 'scenarios')
        self.assertEqual(table['kind'], 'table')
        self.assertEqual(table['columns'], ['Name', 'Description'])
        self.assertEqual(table['rows'], [['Baseline', LONG_DESCRIPTION], ['High', '—']])
        self.assertGreater(len(LONG_DESCRIPTION), 2000)
        self.assertEqual(table['count'], 2)

    def test_a_long_overview_description_is_not_truncated(self):
        view = build_view_sections([f('description', 'Description', 'textarea', LONG_DESCRIPTION)])
        self.assertEqual(view['overview'][0]['text'], LONG_DESCRIPTION)

    def test_table_cells_format_dates_and_checkboxes(self):
        rows = [milestone_row('Kickoff', '2025-01-15T00:00:00Z'), milestone_row('Draft', '2025-03-01')]
        rows[1][2]['value'] = True
        table = section(build_view_sections([
            f('milestones', 'Milestones', 'rows', None, children=milestone_row(None, None), rows=rows)
        ]), 'milestones')
        self.assertEqual(table['columns'], ['Name', 'Due', 'Done', 'Notes'])
        self.assertEqual(table['rows'][0], ['Kickoff', '2025-01-15', 'No', '—'])
        self.assertEqual(table['rows'][1], ['Draft', '2025-03-01', 'Yes', '—'])

    def test_columns_fall_back_to_the_first_row_without_a_template(self):
        rows = f('r', 'R', 'rows', None, rows=[[f('alpha', 'Other title', 'text', 'x')]])
        self.assertEqual(section(build_view_sections([rows]), 'r')['columns'], ['Alpha'])

    def test_collapse_boundary_is_more_than_five(self):
        self.assertIs(section(build_view_sections([milestones(4)]), 'milestones')['collapsed'], False)
        five = section(build_view_sections([milestones(5)]), 'milestones')
        self.assertEqual(five['count'], 5)
        self.assertIs(five['collapsed'], False)
        six = section(build_view_sections([milestones(6)]), 'milestones')
        self.assertEqual(six['count'], 6)
        self.assertIs(six['collapsed'], True)

    def test_list_items_and_empty_list(self):
        view = build_view_sections([
            f('assumptions', 'Assumptions', 'list', ['Gas price flat']),
            f('scenarios', 'Scenarios', 'list', ['base', 'high']),
            f('empty', 'Empty', 'list', None),
        ])
        self.assertEqual(section(view, 'assumptions')['kind'], 'list')
        self.assertEqual(section(view, 'assumptions')['items'], ['Gas price flat'])
        self.assertEqual(section(view, 'scenarios')['count'], 2)
        self.assertEqual(section(view, 'empty')['items'], [])
        self.assertEqual(section(view, 'empty')['count'], 0)

    def test_dict_becomes_pairs_with_nested_arrays_joined(self):
        view = build_view_sections([f('requirements', 'Requirements', 'dict', {'load_growth': 0.02, 'years': [2025, 2030]})])
        requirements = section(view, 'requirements')
        self.assertEqual(requirements['kind'], 'pairs')
        self.assertEqual(requirements['pairs'], [
            {'label': 'load_growth', 'text': '0.02'},
            {'label': 'years', 'text': '2025, 2030'},
        ])
        self.assertEqual(requirements['count'], 2)

    def test_whole_number_floats_read_like_javascript(self):
        view = build_view_sections([f('d', 'D', 'dict', {'a': 2.0, 'b': 1.5, 'c': True})])
        self.assertEqual(section(view, 'd')['pairs'], [
            {'label': 'a', 'text': '2'},
            {'label': 'b', 'text': '1.5'},
            {'label': 'c', 'text': 'Yes'},
        ])

    def test_json_and_readonly_values(self):
        view = build_view_sections([
            f('arr', 'Arr', 'json', ['a', 'b']),
            f('num', 'Num', 'json', 7),
            f('obj', 'Obj', 'readonly', {'outer': {'inner': 1}, 'flag': True, 'none': None}),
            f('empty', 'Empty', 'readonly', None),
        ])
        self.assertEqual(section(view, 'arr'), {
            'key': 'arr', 'label': 'Arr', 'kind': 'list', 'items': ['a', 'b'], 'count': 2, 'collapsed': False,
        })
        self.assertEqual(section(view, 'num')['kind'], 'text')
        self.assertEqual(section(view, 'num')['text'], '7')
        self.assertEqual(section(view, 'obj')['pairs'], [
            {'label': 'outer', 'text': 'inner: 1'},
            {'label': 'flag', 'text': 'Yes'},
            {'label': 'none', 'text': '—'},
        ])
        self.assertEqual(section(view, 'empty')['text'], '—')

    def test_a_readonly_odd_value_does_not_crash(self):
        for odd in ('stray text', 5, 2.5, True, [1, {'a': [None]}], {'a': {'b': [1, 2]}}, [], {}, ''):
            view = build_view_sections([f('odd', 'Odd', 'readonly', odd)])
            self.assertEqual(len(view['sections']), 1, odd)
            json.dumps(view)

    def test_nested_rows_cell_contains_the_nested_text(self):
        handoff = [f('target', 'Target', 'text', None), f('dataset', 'Dataset', 'text', None)]
        topology = f('topology', 'Topology', 'rows', None,
                     children=[f('model', 'Model', 'text', None), f('handoffs', 'Handoffs', 'rows', None, children=handoff)],
                     rows=[
                         [
                             f('model', 'Model', 'text', 'ReEDS'),
                             f('handoffs', 'Handoffs', 'rows', None, children=handoff, rows=[
                                 [f('target', 'Target', 'text', 'PLEXOS'), f('dataset', 'Dataset', 'text', 'capacity.csv')],
                                 [f('target', 'Target', 'text', 'dGen'), f('dataset', 'Dataset', 'text', 'adoption.csv')],
                             ]),
                         ],
                         [
                             f('model', 'Model', 'text', 'PLEXOS'),
                             f('handoffs', 'Handoffs', 'rows', None, children=handoff, rows=[]),
                         ],
                     ])
        table = section(build_view_sections([topology]), 'topology')
        self.assertEqual(table['columns'], ['Model', 'Handoffs'])
        self.assertEqual(table['rows'][0][0], 'ReEDS')
        self.assertEqual(
            table['rows'][0][1],
            'Target: PLEXOS, Dataset: capacity.csv\nTarget: dGen, Dataset: adoption.csv',
        )
        self.assertEqual(table['rows'][1][1], '—')

    def test_a_nested_group_cell_is_multi_line_label_value_text(self):
        people = f('people', 'People', 'rows', None,
                   children=[f('who', 'Who', 'group', None, children=[f('first', 'First', 'text', None)])],
                   rows=[[f('who', 'Who', 'group', None, children=[
                       f('first', 'First', 'text', 'Jane'), f('last', 'Last', 'text', 'Doe'),
                   ])]])
        self.assertEqual(section(build_view_sections([people]), 'people')['rows'][0][0], 'First: Jane\nLast: Doe')

    def test_empty_and_missing_input(self):
        self.assertEqual(build_view_sections([]), {'overview': [], 'sections': []})
        self.assertEqual(build_view_sections(None), {'overview': [], 'sections': []})

    def test_underscore_keys_never_appear(self):
        view = build_view_sections([owner_group(), milestones(2), f('l', 'L', 'list', ['a'])])
        self.assertNotIn('"_', json.dumps(view))


class EntityViewContextTests(TestCase):
    def make(self, kind, metadata, family='default'):
        entity = Entity.objects.create(family=family, kind=kind, name='E')
        EntityVersion.objects.create(entity=entity, version=1, is_current=True, metadata=metadata)
        return entity

    def test_matches_building_the_view_from_the_schema_fields(self):
        meta = {
            'name': 'Reeds', 'type': 'CE', 'description': 'd', 'modeling_team': 'A',
            'scheduled_start': '2026-03-01T00:00:00', 'scheduled_end': '2026-10-01',
            'assumptions': ['a1'], '_entity_pk': 99, '_kind_label': 'Model',
        }
        entity = self.make('model', meta)
        expected = build_view_sections(fields_to_dicts(build_entity_form_fields(meta, ModelSchema)))
        self.assertEqual(entity_view_context(entity), expected)
        self.assertNotIn('_entity_pk', json.dumps(entity_view_context(entity)))

    def test_empty_metadata_renders_dashes(self):
        view = entity_view_context(self.make('model', {}))
        self.assertTrue(view['overview'])
        self.assertTrue(all(row['text'] == '—' for row in view['overview']))

    def test_entity_without_a_current_version(self):
        entity = Entity.objects.create(family='default', kind='model', name='E')
        view = entity_view_context(entity)
        self.assertTrue(all(row['text'] == '—' for row in view['overview']))

    def test_kind_without_a_schema_returns_none(self):
        self.assertIsNone(entity_view_context(self.make('no_such_kind', {'name': 'x'})))
