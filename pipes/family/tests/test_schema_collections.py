# pipes/family/tests/test_schema_collections.py
from django.test import TestCase
from pydantic import BaseModel, ConfigDict, Field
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


class RootMarked(BaseModel):
    """A schema whose own metadata, as a whole, is one item of 'test_view' —
    the class-level counterpart to Middle.leaves' field-level marker."""
    model_config = ConfigDict(json_schema_extra={'pipes_collection_view': 'test_view'})
    label: str


class RootMarkedSub(RootMarked):
    """Subclasses RootMarked without its own model_config, so it inherits the
    same marker — exercises that inheriting the marker is harmless as long as
    nothing calls walk_collection_view on it directly (it's only ever reached
    by recursion here, never as a root)."""
    extra: str | None = None


class HoldsNestedSub(BaseModel):
    nested: list[RootMarkedSub] | None = None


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

    def test_root_class_marker_produces_one_row_for_the_whole_record(self):
        meta = {'label': 'root-item'}
        rows = walk_collection_view(RootMarked, meta, 'test_view', lambda item, ancestors: item)
        self.assertEqual(rows, [meta])

    def test_root_class_marker_passes_empty_ancestors(self):
        captured = []
        walk_collection_view(
            RootMarked, {'label': 'x'}, 'test_view', lambda item, ancestors: captured.append(ancestors))
        self.assertEqual(captured, [[]])

    def test_root_class_marker_for_a_different_view_name_produces_nothing(self):
        rows = walk_collection_view(RootMarked, {'label': 'x'}, 'other_view', lambda i, a: i)
        self.assertEqual(rows, [])

    def test_inherited_root_marker_is_not_double_counted_when_nested(self):
        """RootMarkedSub inherits RootMarked's class-level marker via
        model_config, but it is only ever reached here by recursion into
        HoldsNestedSub.nested, never as a fresh root call — so it must
        produce no extra row from the inherited marker, only whatever a
        field-level marker would separately collect (none here)."""
        meta = {'nested': [{'label': 'a', 'extra': 'x'}, {'label': 'b'}]}
        rows = walk_collection_view(HoldsNestedSub, meta, 'test_view', lambda item, ancestors: item)
        self.assertEqual(rows, [])

    def test_root_class_marker_on_a_subclass_still_works_as_a_fresh_root_call(self):
        """The inherited marker is harmless when nested (above), but still
        fires normally when RootMarkedSub itself is the root of a fresh call
        — e.g. a standalone entity validated against a schema that happens
        to subclass another collection-view root."""
        meta = {'label': 'a', 'extra': 'x'}
        rows = walk_collection_view(RootMarkedSub, meta, 'test_view', lambda item, ancestors: item)
        self.assertEqual(rows, [meta])
