from typing import Optional

from django.test import SimpleTestCase
from pydantic import BaseModel

from pipes.catalog.helpers.metadata_diff import metadata_changes


class Env(BaseModel):
    platform: Optional[str] = None
    packages: Optional[str] = None


class Reqs(BaseModel):
    temporal: Optional[str] = None
    environment: Optional[Env] = None


class Schema(BaseModel):
    type: Optional[str] = None
    requirements: Optional[list[Reqs]] = None
    description: Optional[str] = None


class MetadataChangesTests(SimpleTestCase):
    def test_identical_metadata_has_no_changes(self):
        meta = {'name': 'm', 'requirements': {'spatial': [{'name': 'a', 'extent': 'x'}]}}
        self.assertEqual(metadata_changes(meta, dict(meta)), [])

    def test_none_is_treated_as_empty(self):
        self.assertEqual(metadata_changes(None, None), [])
        self.assertEqual(metadata_changes(None, {'type': 'T'}),
                         [{'label': 'Type', 'before': None, 'after': 'T'}])

    def test_top_level_scalar_change(self):
        self.assertEqual(
            metadata_changes({'type': 'Hydro', 'name': 'm'}, {'type': 'Hydro2', 'name': 'm'}),
            [{'label': 'Type', 'before': 'Hydro', 'after': 'Hydro2'}])

    def test_nested_dict_change_reports_the_leaf_path(self):
        before = {'requirements': {'environment': {'packages': 'numpy', 'platform': 'Linux'}}}
        after = {'requirements': {'environment': {'packages': 'numpy scipy', 'platform': 'Linux'}}}
        self.assertEqual(metadata_changes(before, after), [{
            'label': 'Requirements › Environment › Packages',
            'before': 'numpy', 'after': 'numpy scipy'}])

    def test_same_length_list_of_dicts_is_compared_item_by_item(self):
        before = {'temporal': [{'years': [1], 'extent': 'week'}, {'years': [2]}]}
        after = {'temporal': [{'years': [1], 'extent': 'month'}, {'years': [2]}]}
        self.assertEqual(metadata_changes(before, after), [{
            'label': 'Temporal › #1 › Extent', 'before': 'week', 'after': 'month'}])

    def test_list_of_scalars_or_resized_list_is_one_change(self):
        self.assertEqual(
            metadata_changes({'tags': ['a', 'b']}, {'tags': ['a', 'c']}),
            [{'label': 'Tags', 'before': ['a', 'b'], 'after': ['a', 'c']}])
        self.assertEqual(
            metadata_changes({'spatial': [{'a': 1}]}, {'spatial': [{'a': 1}, {'a': 2}]}),
            [{'label': 'Spatial', 'before': [{'a': 1}], 'after': [{'a': 1}, {'a': 2}]}])

    def test_added_and_removed_fields(self):
        self.assertEqual(
            metadata_changes({'old': 'x', 'keep': 1}, {'keep': 1, 'new': {'k': 'v'}}),
            [{'label': 'New', 'before': None, 'after': {'k': 'v'}},
             {'label': 'Old', 'before': 'x', 'after': None}])

    def test_without_a_schema_changes_are_alphabetical(self):
        # jsonb does not keep key order, so stored order means nothing.
        before = {'b': 1, 'a': 1, 'c': {'z': 1, 'y': 1}}
        after = {'b': 2, 'a': 2, 'c': {'z': 2, 'y': 2}}
        self.assertEqual([c['label'] for c in metadata_changes(before, after)],
                         ['A', 'B', 'C › Y', 'C › Z'])

    def test_with_a_schema_changes_follow_declaration_order_at_every_level(self):
        before = {'description': 'd', 'zzz_extra': 1, 'type': 't',
                  'requirements': [{'environment': {'packages': 'p', 'platform': 'x'},
                                    'temporal': 'w'}]}
        after = {'description': 'D', 'zzz_extra': 2, 'type': 'T',
                 'requirements': [{'environment': {'packages': 'P', 'platform': 'X'},
                                   'temporal': 'W'}]}
        self.assertEqual(
            [c['label'] for c in metadata_changes(before, after, Schema)],
            ['Type',
             'Requirements › #1 › Temporal',
             'Requirements › #1 › Environment › Platform',
             'Requirements › #1 › Environment › Packages',
             'Description',
             'Zzz Extra'])
