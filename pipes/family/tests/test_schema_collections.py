# pipes/family/tests/test_schema_collections.py
from django.test import TestCase
from pydantic import BaseModel, Field
from pipes.family.helpers.schema_collections import walk_collection_view


class Leaf(BaseModel):
    label: str
    flag: bool | None = None


class Middle(BaseModel):
    name: str
    leaves: list[Leaf] | None = Field(default=None, json_schema_extra={'pipes_collection_view': 'test_view'})
    other_leaves: list[Leaf] | None = None  # unmarked — never collected


class Branch(BaseModel):
    middle: Middle | None = None


class Root(BaseModel):
    branches: list[Branch] | None = None
    unrelated: dict | None = None


class WalkCollectionViewTest(TestCase):
    def test_collects_items_from_marked_field_at_depth(self):
        meta = {'branches': [{'middle': {'name': 'm1', 'leaves': [{'label': 'a'}, {'label': 'b'}]}}]}
        rows = walk_collection_view(Root, meta, 'test_view', lambda item, ancestors: item)
        self.assertEqual([r['label'] for r in rows], ['a', 'b'])

    def test_ancestors_carry_field_name_value_and_schema_class(self):
        meta = {'branches': [{'middle': {'name': 'm1', 'leaves': [{'label': 'a'}]}}]}
        captured = []
        walk_collection_view(Root, meta, 'test_view', lambda item, ancestors: captured.append(ancestors))
        ancestors = captured[0]
        field_names = [f['field_name'] for f in ancestors]
        self.assertEqual(field_names, ['branches', 'middle'])
        self.assertEqual(ancestors[-1]['schema_class'], Middle)
        self.assertEqual(ancestors[-1]['value']['name'], 'm1')

    def test_unmarked_list_field_is_not_collected(self):
        meta = {'branches': [{'middle': {'name': 'm1', 'other_leaves': [{'label': 'skip-me'}]}}]}
        rows = walk_collection_view(Root, meta, 'test_view', lambda item, ancestors: item)
        self.assertEqual(rows, [])

    def test_build_row_returning_none_is_dropped(self):
        meta = {'branches': [{'middle': {'name': 'm1', 'leaves': [{'label': 'a'}, {'label': 'b'}]}}]}
        rows = walk_collection_view(
            Root, meta, 'test_view',
            lambda item, ancestors: item if item['label'] == 'b' else None,
        )
        self.assertEqual([r['label'] for r in rows], ['b'])

    def test_missing_marked_field_produces_no_rows_without_error(self):
        meta = {'branches': [{'middle': {'name': 'm1'}}]}
        rows = walk_collection_view(Root, meta, 'test_view', lambda item, ancestors: item)
        self.assertEqual(rows, [])

    def test_none_valued_nested_model_is_skipped_without_error(self):
        """Review Focus: a nested-model field explicitly set to None must not
        raise — it simply contributes no rows."""
        meta = {'branches': [{'middle': None}, {'middle': {'name': 'm2', 'leaves': [{'label': 'c'}]}}]}
        rows = walk_collection_view(Root, meta, 'test_view', lambda item, ancestors: item)
        self.assertEqual([r['label'] for r in rows], ['c'])

    def test_recursion_continues_past_a_match_to_find_other_matches_elsewhere(self):
        meta = {
            'branches': [
                {'middle': {'name': 'm1', 'leaves': [{'label': 'a'}]}},
                {'middle': {'name': 'm2', 'leaves': [{'label': 'b'}]}},
            ],
        }
        rows = walk_collection_view(Root, meta, 'test_view', lambda item, ancestors: item)
        self.assertEqual([r['label'] for r in rows], ['a', 'b'])

    def test_empty_metadata_produces_no_rows(self):
        self.assertEqual(walk_collection_view(Root, {}, 'test_view', lambda i, a: i), [])
