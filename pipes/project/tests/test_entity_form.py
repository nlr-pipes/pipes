import copy

from django.http import QueryDict
from django.test import SimpleTestCase
from pydantic import BaseModel

from pipes.family.contrib.default.schemas.project import ProjectSchema
from pipes.project.helpers.entity_form import (
    ROW_INDEX_PLACEHOLDER,
    build_entity_form_fields,
    read_entity_form_submission,
)
from pipes.project.tests.form_helpers import post_from_fields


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

    def test_non_string_any_value_is_readonly_and_preserved(self):
        meta = sample_meta()
        meta['requirements'] = [{'name': 'r1', 'value': 5}]
        requirements = by_name(build_entity_form_fields(meta, ProjectSchema))['requirements']
        self.assertEqual(by_name(requirements.rows[0])['value'].widget, 'readonly')
        result = read_entity_form_submission(
            meta, ProjectSchema, post_from_fields(build_entity_form_fields(meta, ProjectSchema))
        )
        self.assertEqual(result['requirements'], [{'name': 'r1', 'value': 5}])
        self.assertIsInstance(result['requirements'][0]['value'], int)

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
            ['number', 'number', 'checkbox', 'readonly', 'readonly'],
        )
        post = post_from_fields(fields)
        self.assertEqual(read_entity_form_submission(meta, Local, post), meta)

        del post['flag']
        self.assertNotIn('flag', post)
        result = read_entity_form_submission(meta, Local, post)
        self.assertIs(result['flag'], False)
        self.assertEqual(result['tags'], ['a'])
        self.assertEqual(result['extra'], {'k': 'v'})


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
