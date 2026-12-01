import copy
import json
from enum import Enum
from typing import Optional

from django.http import QueryDict
from django.test import SimpleTestCase
from pydantic import BaseModel

from pipes.family.contrib.default.schemas.project import ProjectSchema
from pipes.family.contrib.default.schemas.project_run import ProjectRunSchema
from pipes.family.contrib.default.schemas.team import TeamSchema
from pipes.domain.helpers.entity_form import (
    ROW_INDEX_PLACEHOLDER,
    build_entity_form_fields,
    field_to_dict,
    fields_to_dicts,
    read_entity_form_submission,
)
from pipes.domain.tests.form_helpers import post_from_fields


def sample_meta():
    return {
        'name': 'Proj',
        'title': 'A title',
        'description': 'Line one\nLine two',
        'owner': {
            'email': 'owner@example.com',
            'first_name': 'Ann',
            'last_name': 'Lee',
            'organization': 'Org',
        },
        'assumptions': [{'name': 'a1', 'description': 'first assumption'}],
        'requirements': [{'name': 'r1', 'value': '5'}],
        'milestones': [
            {'name': 'm1', 'description': 'd1', 'date': '2024-03-01T00:00:00'},
            {'name': 'm2', 'description': 'd2', 'date': '2024-06-01T00:00:00'},
        ],
        'scheduled_start': '2024-01-01T00:00:00',
        'scheduled_end': '2024-12-31T00:00:00',
        'custom': {'a': 1},
    }


def by_name(fields):
    return {f.name: f for f in fields}


class EntityFormBuildTests(SimpleTestCase):
    def test_widget_types_for_project_schema(self):
        fields = by_name(build_entity_form_fields(sample_meta(), ProjectSchema))
        self.assertEqual(fields['name'].widget, 'text')
        self.assertEqual(fields['title'].widget, 'text')
        self.assertEqual(fields['description'].widget, 'textarea')
        self.assertEqual(fields['owner'].widget, 'group')
        for name in ('milestones', 'assumptions', 'requirements'):
            self.assertEqual(fields[name].widget, 'rows', name)
        self.assertEqual(fields['scheduled_start'].widget, 'date')
        self.assertEqual(fields['scheduled_start'].display, '2024-01-01')

    def test_rows_blank_template_uses_index_placeholder(self):
        milestones = by_name(build_entity_form_fields(sample_meta(), ProjectSchema))['milestones']
        self.assertEqual(
            milestones.children[0].post_name, f'milestones.{ROW_INDEX_PLACEHOLDER}.name'
        )
        self.assertEqual(milestones.rows[0][0].post_name, 'milestones.0.name')
        self.assertEqual(milestones.rows[1][0].post_name, 'milestones.1.name')

    def test_label_help_and_required_come_from_schema(self):
        fields = by_name(build_entity_form_fields(sample_meta(), ProjectSchema))
        self.assertEqual(fields['name'].label, 'name')
        self.assertEqual(fields['name'].help, 'human-readable project name')
        self.assertTrue(fields['name'].required)
        self.assertFalse(fields['title'].required)

    def test_non_string_any_value_uses_json_widget_and_is_preserved(self):
        meta = sample_meta()
        meta['requirements'] = [{'name': 'r1', 'value': 5}]
        requirements = by_name(build_entity_form_fields(meta, ProjectSchema))['requirements']
        self.assertEqual(by_name(requirements.rows[0])['value'].widget, 'json')
        result = read_entity_form_submission(
            meta, ProjectSchema, post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        )
        self.assertEqual(result['requirements'], [{'name': 'r1', 'value': 5}])
        self.assertIsInstance(result['requirements'][0]['value'], int)

    def test_any_value_that_is_not_text_uses_the_json_widget(self):
        cases = [
            ([2025, 2030, 2035, 2040], '[2025, 2030, 2035, 2040]'),
            (7, '7'),
            ({'a': 1}, '{"a": 1}'),
            (True, 'true'),
            (1.5, '1.5'),
            (['é'], '["é"]'),
        ]
        for value, display in cases:
            meta = sample_meta()
            meta['requirements'] = [{'name': 'model_years', 'value': value}]
            requirements = by_name(build_entity_form_fields(meta, ProjectSchema))['requirements']
            field = by_name(requirements.rows[0])['value']
            self.assertEqual(field.widget, 'json', value)
            self.assertEqual(field.display, display)

    def test_any_string_missing_or_null_value_keeps_the_text_widget(self):
        for row in ({'name': 'r', 'value': 'x'}, {'name': 'r'}, {'name': 'r', 'value': None}):
            meta = sample_meta()
            meta['requirements'] = [row]
            requirements = by_name(build_entity_form_fields(meta, ProjectSchema))['requirements']
            self.assertEqual(by_name(requirements.rows[0])['value'].widget, 'text')

    def test_number_checkbox_and_unsupported_with_local_schema(self):
        class Local(BaseModel):
            count: int
            ratio: float | None = None
            flag: bool = False
            tags: list[str] = []
            extra: dict = {}

        meta = {'count': 3, 'ratio': 1.5, 'flag': True, 'tags': ['a'], 'extra': {'k': 'v'}}
        fields = build_entity_form_fields(meta, Local)
        self.assertEqual(
            [f.widget for f in fields],
            ['number', 'number', 'checkbox', 'list', 'dict'],
        )
        post = post_from_fields(fields)
        self.assertEqual(read_entity_form_submission(meta, Local, post), meta)

        del post['flag']
        self.assertNotIn('flag', post)
        result = read_entity_form_submission(meta, Local, post)
        self.assertIs(result['flag'], False)
        self.assertEqual(result['tags'], ['a'])
        self.assertEqual(result['extra'], {'k': 'v'})

    def test_unsupported_shapes_stay_readonly(self):
        class Local(BaseModel):
            pairs: list[tuple[str, str]] = []
            mixed: list[str | int] = []
            ids: set[str] = set()

        meta = {'pairs': [], 'mixed': ['a', 1], 'ids': []}
        fields = build_entity_form_fields(meta, Local)
        self.assertEqual([f.widget for f in fields], ['readonly', 'readonly', 'readonly'])
        self.assertEqual(
            read_entity_form_submission(meta, Local, post_from_fields(fields)), meta
        )


class EntityFormReadTests(SimpleTestCase):
    def read(self, meta, post):
        return read_entity_form_submission(meta, ProjectSchema, post)

    def test_round_trip_is_identity(self):
        meta = sample_meta()
        original = copy.deepcopy(meta)
        post = post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        self.assertEqual(self.read(meta, post), original)
        self.assertEqual(meta, original)

    def test_round_trip_through_query_dict(self):
        meta = sample_meta()
        post = post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        query = QueryDict(mutable=True)
        query.update(post)
        self.assertEqual(self.read(meta, query), meta)

    def test_round_trip_keeps_absent_and_null_optionals(self):
        meta = sample_meta()
        for key in ('title', 'description', 'assumptions', 'requirements', 'milestones'):
            del meta[key]
        meta['owner']['last_name'] = None
        del meta['owner']['organization']
        post = post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        self.assertEqual(self.read(meta, post), meta)

    def test_changed_date_is_written_unchanged_date_is_not(self):
        meta = sample_meta()
        post = post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        post['scheduled_start'] = '2024-02-01'
        self.assertEqual(self.read(meta, post)['scheduled_start'], '2024-02-01')
        post['scheduled_start'] = '2024-01-01'
        self.assertEqual(self.read(meta, post)['scheduled_start'], '2024-01-01T00:00:00')

    def test_nested_and_scalar_edits(self):
        meta = sample_meta()
        post = post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        post['owner.email'] = 'new@example.com'
        post['description'] = 'changed'
        expected = copy.deepcopy(meta)
        expected['owner']['email'] = 'new@example.com'
        expected['description'] = 'changed'
        self.assertEqual(self.read(meta, post), expected)

    def test_textarea_crlf_is_normalised(self):
        meta = sample_meta()
        post = post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        post['description'] = 'Line one\r\nLine two'
        self.assertEqual(self.read(meta, post), meta)

    def test_rows_added_removed_and_blank_dropped(self):
        meta = sample_meta()
        post = post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        for key in [k for k in post if k.startswith('milestones.')]:
            del post[key]
        post.update({
            'milestones.0.name': 'm1', 'milestones.0.description': 'd1',
            'milestones.0.date': '2024-03-01',
            'milestones.2.name': 'm3', 'milestones.2.description': '',
            'milestones.2.date': '2024-09-01',
            'milestones.3.name': '', 'milestones.3.description': '', 'milestones.3.date': '',
        })
        milestones = self.read(meta, post)['milestones']
        self.assertEqual(
            milestones,
            [
                {'name': 'm1', 'description': 'd1', 'date': '2024-03-01T00:00:00'},
                {'name': 'm3', 'date': '2024-09-01'},
            ],
        )

    def test_removing_every_row_gives_empty_list(self):
        meta = sample_meta()
        post = post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        for key in [k for k in post if k.startswith('assumptions.')]:
            del post[key]
        self.assertEqual(self.read(meta, post)['assumptions'], [])

    def test_unparsable_values_are_kept_raw(self):
        meta = sample_meta()
        post = post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        post['scheduled_end'] = 'not-a-date'
        self.assertEqual(self.read(meta, post)['scheduled_end'], 'not-a-date')

        class Local(BaseModel):
            count: int

        self.assertEqual(
            read_entity_form_submission({'count': 1}, Local, {'count': 'abc'}), {'count': 'abc'}
        )
        self.assertEqual(
            read_entity_form_submission({'count': 1}, Local, {'count': '7'}), {'count': 7}
        )


class EntityFormHardeningTests(SimpleTestCase):
    def test_non_finite_numbers_are_kept_as_raw_text(self):
        class Local(BaseModel):
            count: int
            ratio: float

        for text in ('nan', 'inf', '-Infinity', '1e999'):
            result = read_entity_form_submission(
                {'count': 1, 'ratio': 1.5}, Local, {'count': '1', 'ratio': text}
            )
            self.assertEqual(result['ratio'], text, text)
        result = read_entity_form_submission(
            {'count': 1, 'ratio': 1.5}, Local, {'count': 'nan', 'ratio': '2.5'}
        )
        self.assertEqual((result['count'], result['ratio']), ('nan', 2.5))

    def test_oversized_row_index_is_ignored_not_an_error(self):
        meta = sample_meta()
        post = post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        post['milestones.' + '9' * 5000 + '.name'] = 'hostile'
        post['milestones.1234567.name'] = 'also ignored'
        self.assertEqual(read_entity_form_submission(meta, ProjectSchema, post), meta)

    def test_attempted_date_with_a_time_is_shown_in_full(self):
        meta = sample_meta()
        meta['scheduled_end'] = '2026-06-01T10:00'
        fields = {f.name: f for f in build_entity_form_fields(meta, ProjectSchema)}
        self.assertEqual(fields['scheduled_end'].display, '2026-06-01T10:00')
        # Midnight timestamps still collapse to the bare date.
        self.assertEqual(fields['scheduled_start'].display, '2024-01-01')

    def test_unchanged_dates_round_trip_untouched(self):
        meta = sample_meta()
        meta['scheduled_end'] = '2026-06-01T10:00'
        post = post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        self.assertEqual(read_entity_form_submission(meta, ProjectSchema, post), meta)


class EntityFormJsonValueTests(SimpleTestCase):
    def meta_with(self, *rows):
        meta = sample_meta()
        meta['requirements'] = list(rows)
        return meta

    def read(self, meta, **posted):
        post = post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        post.update({f'requirements.0.{key}': value for key, value in posted.items()})
        return read_entity_form_submission(meta, ProjectSchema, post)

    def test_untouched_round_trip_is_identity_for_non_string_values(self):
        for value in ([2025, 2030, 2035, 2040], {'a': [1, {'b': None}]}, 7, True, 1.5, ['a', 'é'], []):
            meta = self.meta_with({'name': 'r', 'value': value})
            original = copy.deepcopy(meta)
            result = self.read(meta)
            self.assertEqual(result, original, value)
            self.assertIs(type(result['requirements'][0]['value']), type(value))

    def test_surrounding_whitespace_counts_as_untouched(self):
        meta = self.meta_with({'name': 'r', 'value': [1, 2]})
        self.assertEqual(self.read(meta, value='  [1, 2]  '), meta)

    def test_edited_list_text_is_stored_as_a_list(self):
        meta = self.meta_with({'name': 'r', 'value': [2025, 2030, 2035, 2040]})
        result = self.read(meta, value='[2025, 2030]')
        self.assertEqual(result['requirements'][0]['value'], [2025, 2030])

    def test_invalid_json_is_kept_as_the_raw_string(self):
        meta = self.meta_with({'name': 'r', 'value': [2025, 2030, 2035, 2040]})
        result = self.read(meta, value='[2025, 2030')
        self.assertEqual(result['requirements'][0]['value'], '[2025, 2030')

    def test_unsafe_or_non_finite_json_is_kept_as_the_raw_string(self):
        meta = self.meta_with({'name': 'r', 'value': [1]})
        for text in ('NaN', '[NaN]', '[1e999]', 'Infinity', '-Infinity', '[-Infinity]', '[' * 100000):
            result = self.read(meta, value=text)
            self.assertEqual(result['requirements'][0]['value'], text, text[:20])

    def test_scalar_edits_are_parsed(self):
        meta = self.meta_with({'name': 'r', 'value': 7})
        self.assertEqual(self.read(meta, value='8')['requirements'][0]['value'], 8)
        self.assertEqual(self.read(meta, value='abc')['requirements'][0]['value'], 'abc')
        self.assertIs(self.read(meta, value='true')['requirements'][0]['value'], True)

    def test_blank_json_value_is_written_as_empty_string(self):
        meta = self.meta_with({'name': 'r', 'value': [1]})
        self.assertEqual(self.read(meta, value='')['requirements'][0]['value'], '')

    def test_new_row_with_list_text_stores_a_list(self):
        meta = self.meta_with()
        post = {'requirements.0.name': 'y', 'requirements.0.value': '[1, 2]'}
        result = read_entity_form_submission(meta, ProjectSchema, post)
        self.assertEqual(result['requirements'], [{'name': 'y', 'value': [1, 2]}])

    def test_new_row_with_other_text_stores_a_string(self):
        meta = self.meta_with()
        for text, expected in (('5', '5'), ('abc', 'abc'), ('[1, 2', '[1, 2'), ('{bad}', '{bad}')):
            post = {'requirements.0.name': 'y', 'requirements.0.value': text}
            result = read_entity_form_submission(meta, ProjectSchema, post)
            self.assertEqual(result['requirements'][0]['value'], expected)

    def test_new_row_with_json_bomb_text_stays_a_string(self):
        post = {'requirements.0.name': 'y', 'requirements.0.value': '[' * 100000}
        result = read_entity_form_submission(self.meta_with(), ProjectSchema, post)
        self.assertEqual(result['requirements'][0]['value'], '[' * 100000)

    def test_stored_string_that_looks_like_json_stays_a_string_until_changed(self):
        meta = self.meta_with({'name': 'r', 'value': '[1,2]'})
        self.assertEqual(self.read(meta)['requirements'][0]['value'], '[1,2]')
        self.assertEqual(self.read(meta, value='[3]')['requirements'][0]['value'], [3])
        self.assertEqual(self.read(meta, value='{"a": 1}')['requirements'][0]['value'], {'a': 1})

    def test_row_with_only_a_json_value_counts_as_content(self):
        meta = self.meta_with()
        post = {'requirements.0.name': '', 'requirements.0.value': '[1]'}
        result = read_entity_form_submission(meta, ProjectSchema, post)
        self.assertEqual(len(result['requirements']), 1)


def run_meta():
    return {
        'name': 'Run 1',
        'description': 'First run',
        'assumptions': ['  leading and trailing  ', 'second'],
        'requirements': {'load_growth': 0.02, 'years': [2025, 2030]},
        'scenarios': [],
        'scheduled_start': '2026-01-01T00:00:00',
        'scheduled_end': '2026-12-31T00:00:00',
        'topology': [
            {
                'from_model': 'A',
                'to_model': 'B',
                'handoffs': [
                    {'description': 'h1', 'scheduled_start': '', 'scheduled_end': '2026-06-01', 'notes': 'n1'},
                    {'description': 'h2', 'scheduled_start': '2026-02-01', 'scheduled_end': '2026-07-01', 'notes': ''},
                ],
            },
            {'from_model': 'B', 'to_model': 'C', 'handoffs': []},
        ],
        'unknown_extra': {'keep': ['me']},
    }


class LocalLists(BaseModel):
    tags: list[str] = []
    ids: list[int] = []
    weights: list[float] | None = None
    extra: dict = {}
    opt_extra: dict[str, int] | None = None


class EntityFormListWidgetTests(SimpleTestCase):
    def build(self, meta, schema=LocalLists):
        return by_name(build_entity_form_fields(meta, schema))

    def read(self, meta, **posted):
        post = post_from_fields(build_entity_form_fields(meta, LocalLists))
        post.update(posted)
        return read_entity_form_submission(meta, LocalLists, post)

    def test_widgets_and_display(self):
        meta = {'tags': ['a', 'b'], 'ids': [1, 2], 'weights': [1.5], 'extra': {'k': 'v'}}
        fields = self.build(meta)
        self.assertEqual(fields['tags'].widget, 'list')
        self.assertEqual(fields['tags'].display, 'a\nb')
        self.assertEqual(fields['ids'].widget, 'list')
        self.assertEqual(fields['ids'].display, '1\n2')
        self.assertEqual(fields['weights'].widget, 'list')
        self.assertEqual(fields['weights'].display, '1.5')
        self.assertEqual(fields['extra'].widget, 'dict')
        self.assertEqual(fields['extra'].display, '{"k": "v"}')
        self.assertEqual(fields['opt_extra'].widget, 'dict')
        self.assertEqual(fields['opt_extra'].display, '')
        self.assertEqual(self.build({'tags': []})['tags'].display, '')
        self.assertEqual(self.build({'tags': None})['tags'].display, '')

    def test_untouched_round_trip_is_identity(self):
        for meta in (
            {},
            {'tags': [], 'ids': [], 'weights': None, 'extra': {}, 'opt_extra': None},
            {'tags': [' a ', 'b', ''], 'ids': [3], 'weights': [1, 2.5], 'extra': {'x': [1, {'y': None}]}},
            {'tags': ['é'], 'extra': {'é': 'ü'}, 'opt_extra': {'a': 1}},
        ):
            original = copy.deepcopy(meta)
            result = self.read(meta)
            self.assertEqual(result, original)
            self.assertEqual(list(result), list(original))

    def test_crlf_in_unedited_text_counts_as_untouched(self):
        meta = {'tags': [' a ', 'b']}
        self.assertEqual(self.read(meta, tags=' a \r\nb'), meta)

    def test_edited_text_adds_and_removes_lines(self):
        meta = {'tags': [' a ', 'b']}
        self.assertEqual(self.read(meta, tags='a\r\nb\n\n  c  \n')['tags'], ['a', 'b', 'c'])
        self.assertEqual(self.read(meta, tags='b')['tags'], ['b'])

    def test_blank_handling(self):
        self.assertEqual(self.read({'tags': ['a']}, tags='')['tags'], [])
        self.assertEqual(self.read({'tags': ['a']}, tags='  \n \n')['tags'], [])
        self.assertEqual(self.read({'tags': []}, tags='')['tags'], [])
        self.assertNotIn('tags', self.read({}, tags=''))
        self.assertIsNone(self.read({'tags': None}, tags='')['tags'])
        self.assertEqual(self.read({}, tags='x')['tags'], ['x'])
        self.assertEqual(self.read({'tags': None}, tags='x')['tags'], ['x'])

    def test_numeric_items_are_coerced_and_bad_ones_stay_raw(self):
        meta = {'ids': [1], 'weights': [1.5]}
        result = self.read(meta, ids='4\n5\nabc\n6.5', weights='2\n0.5\nnan\nx')
        self.assertEqual(result['ids'], [4, 5, 'abc', '6.5'])
        self.assertEqual(result['weights'], [2.0, 0.5, 'nan', 'x'])
        self.assertIs(type(result['ids'][0]), int)
        self.assertIs(type(result['weights'][0]), float)

    def test_string_items_stay_strings(self):
        self.assertEqual(self.read({'tags': ['a']}, tags='1\n2')['tags'], ['1', '2'])

    def test_stored_value_of_the_wrong_shape_is_readonly(self):
        for meta in (
            {'tags': 'not a list'},
            {'tags': ['a\nb']},
            {'tags': ['a\rb']},
            {'tags': [1, 2]},
            {'tags': [{'a': 1}]},
            {'tags': [['a']]},
            {'ids': [True]},
            {'ids': [1.5]},
            {'weights': [None]},
        ):
            key = next(iter(meta))
            self.assertEqual(self.build(meta)[key].widget, 'readonly', meta)
            self.assertEqual(self.read(meta, **{key: 'changed'}), meta, meta)

    def test_item_text_is_escaped_in_the_rendered_textarea(self):
        from django.template.loader import render_to_string

        fields = self.build({'tags': ['<b>"x"</b>']})
        html = render_to_string('partials/entity-form-field.html', {'f': fields['tags']})
        self.assertIn('<textarea', html)
        self.assertIn('&lt;b&gt;&quot;x&quot;&lt;/b&gt;', html)
        self.assertNotIn('<b>', html)


class EntityFormNumericListRecoveryTests(SimpleTestCase):
    def test_raw_text_left_in_a_numeric_list_stays_editable(self):
        meta = {'ids': [1, 'abc'], 'weights': [1.5, 'x']}
        fields = by_name(build_entity_form_fields(meta, LocalLists))
        self.assertEqual(fields['ids'].widget, 'list')
        self.assertEqual(fields['ids'].display, '1\nabc')
        self.assertEqual(fields['weights'].widget, 'list')
        post = post_from_fields(list(fields.values()))
        self.assertEqual(read_entity_form_submission(meta, LocalLists, post), meta)
        post['ids'] = '1\n2'
        post['weights'] = '1.5\n2'
        result = read_entity_form_submission(meta, LocalLists, post)
        self.assertEqual(result['ids'], [1, 2])
        self.assertEqual(result['weights'], [1.5, 2.0])

    def test_items_with_newlines_or_other_types_are_still_readonly(self):
        for meta in ({'ids': ['a\nb']}, {'ids': [None]}, {'ids': [[1]]}, {'ids': [{'a': 1}]}):
            fields = by_name(build_entity_form_fields(meta, LocalLists))
            self.assertEqual(fields['ids'].widget, 'readonly', meta)


class EntityFormDictWidgetTests(SimpleTestCase):
    def read(self, meta, **posted):
        post = post_from_fields(build_entity_form_fields(meta, LocalLists))
        post.update(posted)
        return read_entity_form_submission(meta, LocalLists, post)

    def test_empty_dict_displays_braces(self):
        fields = by_name(build_entity_form_fields({'extra': {}}, LocalLists))
        self.assertEqual(fields['extra'].display, '{}')

    def test_surrounding_whitespace_counts_as_untouched(self):
        meta = {'extra': {'a': [1, 2]}}
        self.assertEqual(self.read(meta, extra='  {"a": [1, 2]}\n'), meta)

    def test_edited_valid_json_object_replaces_the_dict(self):
        meta = {'extra': {'a': 1}}
        self.assertEqual(self.read(meta, extra='{"b": {"c": [1]}}')['extra'], {'b': {'c': [1]}})
        self.assertEqual(self.read({}, extra='{"b": 1}')['extra'], {'b': 1})
        self.assertEqual(self.read({'opt_extra': None}, opt_extra='{"b": 1}')['opt_extra'], {'b': 1})

    def test_invalid_or_non_object_json_stays_the_raw_string(self):
        meta = {'extra': {'a': 1}}
        for text in ('{"a": ', 'not json', '[1, 2]', '5', '"s"', 'null', 'true'):
            self.assertEqual(self.read(meta, extra=text)['extra'], text, text)

    def test_hostile_json_does_not_crash(self):
        meta = {'extra': {'a': 1}}
        for text in ('{"a": NaN}', '{"a": Infinity}', '{"a": 1e999}', '{"a": -Infinity}',
                     '[' * 100000, '{"a":' * 100000, '{"a": ' + '9' * 5000 + '}'):
            self.assertEqual(self.read(meta, extra=text)['extra'], text, text[:20])

    def test_a_raw_string_left_by_a_failed_edit_survives_an_untouched_submit(self):
        meta = {'extra': '{"a": '}
        fields = by_name(build_entity_form_fields(meta, LocalLists))
        self.assertEqual(fields['extra'].widget, 'dict')
        self.assertEqual(fields['extra'].display, '{"a": ')
        self.assertEqual(self.read(meta), meta)

    def test_blank_handling(self):
        self.assertEqual(self.read({'extra': {'a': 1}}, extra='')['extra'], {})
        self.assertNotIn('extra', self.read({}, extra=''))
        self.assertIsNone(self.read({'extra': None}, extra='')['extra'])
        self.assertEqual(self.read({'extra': {}}, extra='')['extra'], {})


class EntityFormProjectRunTests(SimpleTestCase):
    def test_widgets_for_project_run_schema(self):
        fields = by_name(build_entity_form_fields(run_meta(), ProjectRunSchema))
        self.assertEqual(fields['name'].widget, 'text')
        self.assertEqual(fields['description'].widget, 'textarea')
        self.assertEqual(fields['assumptions'].widget, 'list')
        self.assertEqual(fields['scenarios'].widget, 'list')
        self.assertEqual(fields['requirements'].widget, 'dict')
        self.assertEqual(fields['requirements'].display, '{"load_growth": 0.02, "years": [2025, 2030]}')
        self.assertEqual(fields['scheduled_start'].widget, 'date')
        self.assertEqual(fields['scheduled_start'].display, '2026-01-01')
        self.assertEqual(fields['topology'].widget, 'rows')
        self.assertEqual(len(fields['topology'].rows), 2)
        first = by_name(fields['topology'].rows[0])
        self.assertEqual(first['from_model'].widget, 'text')
        self.assertEqual(first['handoffs'].widget, 'rows')
        self.assertEqual(len(first['handoffs'].rows), 2)
        self.assertEqual(first['handoffs'].rows[0][0].post_name, 'topology.0.handoffs.0.description')
        self.assertEqual(
            first['handoffs'].children[0].post_name,
            f'topology.0.handoffs.{ROW_INDEX_PLACEHOLDER}.description',
        )
        # the blank template row of topology nests a blank handoffs template
        template = by_name(fields['topology'].children)
        self.assertEqual(template['handoffs'].widget, 'rows')

    def test_untouched_round_trip_is_identity(self):
        meta = run_meta()
        original = copy.deepcopy(meta)
        post = post_from_fields(build_entity_form_fields(meta, ProjectRunSchema))
        result = read_entity_form_submission(meta, ProjectRunSchema, post)
        self.assertEqual(result, original)
        self.assertEqual(result['assumptions'], ['  leading and trailing  ', 'second'])
        self.assertEqual(result['scenarios'], [])
        self.assertEqual(result['requirements'], {'load_growth': 0.02, 'years': [2025, 2030]})
        self.assertEqual(result['unknown_extra'], {'keep': ['me']})

    def test_round_trip_through_query_dict(self):
        meta = run_meta()
        post = QueryDict(mutable=True)
        post.update(post_from_fields(build_entity_form_fields(meta, ProjectRunSchema)))
        self.assertEqual(read_entity_form_submission(meta, ProjectRunSchema, post), meta)

    def test_editing_run_fields(self):
        meta = run_meta()
        post = post_from_fields(build_entity_form_fields(meta, ProjectRunSchema))
        post['assumptions'] = 'only one'
        post['scenarios'] = 's1\r\ns2'
        post['requirements'] = '{"a": 1}'
        post['topology.0.handoffs.1.notes'] = 'edited'
        result = read_entity_form_submission(meta, ProjectRunSchema, post)
        self.assertEqual(result['assumptions'], ['only one'])
        self.assertEqual(result['scenarios'], ['s1', 's2'])
        self.assertEqual(result['requirements'], {'a': 1})
        self.assertEqual(result['topology'][0]['handoffs'][1]['notes'], 'edited')
        self.assertEqual(result['topology'][0]['handoffs'][0], meta['topology'][0]['handoffs'][0])

    def test_invalid_requirements_json_stays_the_raw_string(self):
        meta = run_meta()
        post = post_from_fields(build_entity_form_fields(meta, ProjectRunSchema))
        post['requirements'] = '{"a": '
        result = read_entity_form_submission(meta, ProjectRunSchema, post)
        self.assertEqual(result['requirements'], '{"a": ')

    def test_minimal_run_without_optional_keys_round_trips(self):
        meta = {'name': 'R', 'scheduled_start': '2026-01-01', 'scheduled_end': '2026-02-01'}
        post = post_from_fields(build_entity_form_fields(meta, ProjectRunSchema))
        self.assertEqual(read_entity_form_submission(meta, ProjectRunSchema, post), meta)


class FieldToDictTests(SimpleTestCase):
    KEYS = {'name', 'label', 'widget', 'value', 'display', 'required', 'help', 'children', 'rows', 'choices'}

    def run_meta(self):
        return {
            'name': 'Run',
            'description': 'd',
            'assumptions': ['a1', 'a2'],
            'requirements': {'load_growth': 0.02},
            'scheduled_start': '2026-03-01',
            'scheduled_end': '2026-12-01',
            'topology': [
                {
                    'from_model': 'A',
                    'to_model': 'B',
                    'handoffs': [
                        {'description': 'h1', 'scheduled_end': '2026-06-01'},
                        {'description': 'h2', 'scheduled_end': '2026-07-01', 'notes': 'n'},
                    ],
                }
            ],
        }

    def descriptors(self):
        return fields_to_dicts(build_entity_form_fields(self.run_meta(), ProjectRunSchema))

    def walk(self, items):
        for item in items:
            yield item
            yield from self.walk(item['children'])
            for row in item['rows']:
                yield from self.walk(row)

    def test_every_descriptor_has_exactly_the_documented_keys(self):
        for item in self.walk(self.descriptors()):
            self.assertEqual(set(item), self.KEYS)

    def test_is_json_serialisable(self):
        json.dumps(self.descriptors())

    def test_no_underscore_entries(self):
        self.assertFalse([i for i in self.walk(self.descriptors()) if i['name'].startswith('_')])

    def test_missing_optional_value_is_none_not_sentinel(self):
        meta = self.run_meta()
        del meta['description']
        item = by_name_dict(fields_to_dicts(build_entity_form_fields(meta, ProjectRunSchema)))
        self.assertIsNone(item['description']['value'])
        for entry in self.walk(self.descriptors()):
            json.dumps(entry['value'])

    def test_rows_nesting_is_preserved(self):
        item = by_name_dict(self.descriptors())
        topology = item['topology']
        self.assertEqual(topology['widget'], 'rows')
        self.assertEqual(len(topology['rows']), 1)
        row = by_name_dict(topology['rows'][0])
        self.assertEqual(row['from_model']['value'], 'A')
        self.assertEqual(row['handoffs']['widget'], 'rows')
        self.assertEqual(len(row['handoffs']['rows']), 2)
        self.assertEqual(by_name_dict(row['handoffs']['rows'][1])['notes']['value'], 'n')
        self.assertTrue(topology['children'])  # blank template row

    def test_requirements_dict_and_assumptions_list(self):
        item = by_name_dict(self.descriptors())
        self.assertEqual(item['requirements']['widget'], 'dict')
        self.assertEqual(item['requirements']['value'], {'load_growth': 0.02})
        self.assertEqual(item['assumptions']['widget'], 'list')
        self.assertEqual(item['assumptions']['value'], ['a1', 'a2'])

    def test_field_to_dict_single(self):
        field = build_entity_form_fields({'name': 'X'}, ProjectRunSchema)[0]
        self.assertEqual(set(field_to_dict(field)), self.KEYS)


def by_name_dict(items):
    return {i['name']: i for i in items}


def team_meta():
    return {
        'name': 'Alpha',
        'description': 'The alpha team',
        'members': [
            {'email': 'a@x.com', 'first_name': 'Ann', 'last_name': 'Lee', 'organization': 'Org'},
            {'email': 'b@x.com', 'first_name': 'Bob', 'last_name': 'Ray', 'organization': 'Org2'},
        ],
    }


class TeamFormTests(SimpleTestCase):
    def test_team_schema_fields_classify(self):
        fields = by_name(build_entity_form_fields(team_meta(), TeamSchema))
        self.assertEqual(fields['name'].widget, 'text')
        self.assertEqual(fields['description'].widget, 'textarea')
        self.assertEqual(fields['members'].widget, 'rows')
        self.assertEqual(
            {c.name for c in fields['members'].children},
            {'email', 'first_name', 'last_name', 'organization'},
        )
        self.assertEqual(len(fields['members'].rows), 2)

    def test_untouched_round_trip_is_identity(self):
        meta = team_meta()
        post = post_from_fields(build_entity_form_fields(meta, TeamSchema))
        self.assertEqual(read_entity_form_submission(meta, TeamSchema, post), meta)

    def test_dropping_all_member_rows_yields_an_empty_list(self):
        meta = team_meta()
        post = post_from_fields(build_entity_form_fields(meta, TeamSchema))
        for key in [k for k in post if k.startswith('members.')]:
            del post[key]
        result = read_entity_form_submission(meta, TeamSchema, post)
        self.assertEqual(result['members'], [])

    def test_only_blank_member_rows_yields_an_empty_list(self):
        meta = team_meta()
        post = post_from_fields(build_entity_form_fields(meta, TeamSchema))
        for key in [k for k in post if k.startswith('members.')]:
            post[key] = ''
        result = read_entity_form_submission(meta, TeamSchema, post)
        self.assertEqual(result['members'], [])


class Color(str, Enum):
    RED = 'RED'
    GREEN = 'GREEN'


class Plain(Enum):
    ONE = 1
    TWO = 2


class MixedEnum(Enum):
    A = 'a'
    B = 2


class EnumHolder(BaseModel):
    required_color: Color
    defaulted_color: Color = Color.RED
    optional_color: Color | None = None
    union_color: Optional[Color] = None
    plain: Plain | None = None
    mixed: MixedEnum | None = None
    note: str = ''


class SelectWidgetTests(SimpleTestCase):
    def build(self, meta):
        return by_name(build_entity_form_fields(meta, EnumHolder))

    def test_string_enum_is_a_select_with_its_values_in_order(self):
        fields = self.build({'required_color': 'RED'})
        for name in ('required_color', 'defaulted_color', 'optional_color', 'union_color'):
            self.assertEqual(fields[name].widget, 'select', name)
            self.assertEqual(fields[name].choices, ['RED', 'GREEN'], name)

    def test_non_string_and_mixed_enums_keep_the_existing_classification(self):
        fields = self.build({})
        self.assertNotEqual(fields['plain'].widget, 'select')
        self.assertNotEqual(fields['mixed'].widget, 'select')
        self.assertEqual(fields['plain'].choices, [])
        self.assertEqual(fields['mixed'].choices, [])

    def test_choices_is_a_list_on_every_field(self):
        for item in build_entity_form_fields({'required_color': 'RED'}, EnumHolder):
            self.assertIsInstance(item.choices, list, item.name)
        self.assertEqual(self.build({})['note'].choices, [])

    def test_display_and_value_are_the_stored_string(self):
        fields = self.build({'required_color': 'GREEN'})
        self.assertEqual(fields['required_color'].display, 'GREEN')
        self.assertEqual(fields['required_color'].value, 'GREEN')

    def test_display_is_empty_when_absent_or_null(self):
        fields = self.build({'optional_color': None})
        self.assertEqual(fields['required_color'].display, '')
        self.assertEqual(fields['optional_color'].display, '')
        self.assertIsNone(fields['optional_color'].value)

    def test_optional_flag_follows_the_annotation_not_the_default(self):
        fields = self.build({})
        self.assertFalse(fields['required_color'].optional)
        self.assertFalse(fields['defaulted_color'].optional)
        self.assertTrue(fields['optional_color'].optional)
        self.assertTrue(fields['union_color'].optional)

    def test_descriptor_carries_choices(self):
        descriptor = field_to_dict(self.build({'required_color': 'RED'})['required_color'])
        self.assertEqual(descriptor['widget'], 'select')
        self.assertEqual(descriptor['choices'], ['RED', 'GREEN'])
        self.assertEqual(descriptor['value'], 'RED')
        text = field_to_dict(self.build({})['note'])
        self.assertEqual(text['choices'], [])

    def read(self, meta, **post_over):
        post = post_from_fields(build_entity_form_fields(meta, EnumHolder))
        post.update(post_over)
        return read_entity_form_submission(meta, EnumHolder, post)

    def test_untouched_submit_is_identity_for_every_stored_shape(self):
        for meta in (
            {},
            {'required_color': 'RED'},
            {'required_color': 'GREEN', 'optional_color': 'RED', 'union_color': None},
            {'required_color': 'RED', 'optional_color': None},
            {'required_color': 'NOT-A-COLOR'},
            {'required_color': ''},
        ):
            self.assertEqual(self.read(meta), meta, meta)

    def test_changed_value_is_kept_as_the_posted_string(self):
        result = self.read({'required_color': 'RED'}, required_color='GREEN')
        self.assertEqual(result['required_color'], 'GREEN')
        self.assertIsInstance(result['required_color'], str)
        self.assertNotIsInstance(result['required_color'], Color)

    def test_value_outside_the_enum_is_kept_for_the_validator(self):
        result = self.read({'required_color': 'RED'}, required_color='BLUE')
        self.assertEqual(result['required_color'], 'BLUE')

    def test_blank_over_stored_is_empty_when_required_and_null_when_optional(self):
        result = self.read(
            {'required_color': 'RED', 'optional_color': 'GREEN'},
            required_color='', optional_color='',
        )
        self.assertEqual(result['required_color'], '')
        self.assertIsNone(result['optional_color'])

    def test_blank_over_absent_or_null_stays_as_it_was(self):
        result = self.read({}, optional_color='', required_color='')
        self.assertNotIn('optional_color', result)
        self.assertNotIn('required_color', result)
        result = self.read({'optional_color': None}, optional_color='')
        self.assertIsNone(result['optional_color'])

    def test_setting_a_value_over_absent(self):
        result = self.read({}, optional_color='GREEN')
        self.assertEqual(result['optional_color'], 'GREEN')

    def test_task_schema_status_is_the_only_select(self):
        from pipes.family.contrib.default.schemas.task import TaskSchema

        fields = by_name(build_entity_form_fields({'name': 'T', 'label': 'L'}, TaskSchema))
        selects = [name for name, f in fields.items() if f.widget == 'select']
        self.assertEqual(selects, ['status'])
        self.assertEqual(fields['status'].choices, ['PENDING', 'RUNNING', 'SUCCESS', 'FAILURE'])


class LockedFormFieldsTests(SimpleTestCase):
    """A model run's fixed fields are shown read-only; their stored values round-trip untouched."""

    META = {
        'name': 'Run',
        'description': 'd',
        'version': 'v1.2',
        'config': {'threads': 4, 'flags': ['x']},
        'env_deps': {'python': '3.12'},
    }

    def build(self, kind='model_run', meta=None):
        from pipes.family.contrib.default.schemas.model_run import ModelRunSchema

        return by_name(build_entity_form_fields(meta or self.META, ModelRunSchema, kind=kind))

    def read(self, post, meta=None, kind='model_run'):
        from pipes.family.contrib.default.schemas.model_run import ModelRunSchema

        return read_entity_form_submission(meta or self.META, ModelRunSchema, post, kind=kind)

    def test_the_locked_set_is_the_fields_whose_model_run_rule_always_conflicts(self):
        from pipes.domain.helpers.entity_form import LOCKED_FORM_FIELDS
        from pipes.family.contrib.default.policies.field_rules import model_run

        always = {name for name, rule in model_run.RULES.items() if rule is model_run.fixed_rule}
        self.assertEqual(LOCKED_FORM_FIELDS['model_run'], always)
        self.assertEqual(always, {'version', 'config', 'env_deps'})

    def test_locked_fields_are_readonly_with_their_value_and_a_note(self):
        fields = self.build()
        for name in ('version', 'config', 'env_deps'):
            self.assertEqual(fields[name].widget, 'readonly', name)
            self.assertIn('create a new model run instead', fields[name].locked_note)
        self.assertEqual(fields['version'].display, 'v1.2')
        self.assertEqual(json.loads(fields['config'].display), self.META['config'])
        self.assertEqual(json.loads(fields['env_deps'].display), self.META['env_deps'])
        self.assertEqual(fields['name'].widget, 'text')
        self.assertEqual(fields['description'].widget, 'textarea')

    def test_another_kind_or_no_kind_is_not_locked(self):
        self.assertEqual(self.build(kind=None)['config'].widget, 'dict')
        self.assertEqual(self.build(kind='model')['version'].widget, 'text')

    def test_an_untouched_submit_round_trips(self):
        from pipes.family.contrib.default.schemas.model_run import ModelRunSchema

        fields = build_entity_form_fields(self.META, ModelRunSchema, kind='model_run')
        self.assertEqual(self.read(post_from_fields(fields)), self.META)

    def test_a_posted_value_for_a_locked_field_is_still_read(self):
        post = {'name': 'Run', 'description': 'd', 'config': '{"threads": 8}'}
        self.assertEqual(self.read(post)['config'], {'threads': 8})
        self.assertEqual(self.read({'name': 'Run', 'version': 'v9'})['version'], 'v9')

    def test_a_locked_field_missing_from_the_post_keeps_the_stored_value(self):
        result = self.read({'name': 'Run', 'description': 'd'})
        self.assertEqual(result['config'], self.META['config'])
        self.assertEqual(result['env_deps'], self.META['env_deps'])
        self.assertEqual(result['version'], 'v1.2')

    def test_without_a_kind_a_missing_dict_is_cleared(self):
        self.assertEqual(self.read({'name': 'Run'}, kind=None)['config'], {})
