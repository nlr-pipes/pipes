from django.test import SimpleTestCase

from pipes.family.helpers.metadata_form import _restore_null_keys


class RestoreNullKeysTests(SimpleTestCase):
    def test_puts_back_a_null_key_the_form_left_out_at_any_depth(self):
        before = {'a': None, 'req': {'env': [{'misc': None, 'platform': 'x'}]}}
        after = {'req': {'env': [{'platform': 'x'}]}}
        self.assertEqual(_restore_null_keys(before, after), before)

    def test_a_cleared_value_is_not_restored(self):
        self.assertEqual(_restore_null_keys({'org': 'NLR'}, {}), {})

    def test_a_key_never_stored_is_not_added(self):
        self.assertEqual(_restore_null_keys({}, {'org': 'NLR'}), {'org': 'NLR'})

    def test_new_values_win_over_stored_nulls(self):
        self.assertEqual(_restore_null_keys({'org': None}, {'org': 'NLR'}), {'org': 'NLR'})

    def test_added_list_rows_are_kept_and_removed_rows_dropped(self):
        before = {'rows': [{'a': 1, 'b': None}]}
        self.assertEqual(_restore_null_keys(before, {'rows': [{'a': 1}, {'a': 2}]}),
                         {'rows': [{'a': 1, 'b': None}, {'a': 2}]})
        self.assertEqual(_restore_null_keys({'rows': [{'a': 1}, {'a': 2}]}, {'rows': []}),
                         {'rows': []})

    def test_does_not_modify_its_arguments(self):
        before = {'x': {'y': None}}
        after = {'x': {}}
        _restore_null_keys(before, after)
        self.assertEqual(after, {'x': {}})
        self.assertEqual(before, {'x': {'y': None}})
