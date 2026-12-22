import re

from django.template import Context, Template
from django.test import SimpleTestCase

from pipes.notification.templatetags.email_tags import email_value, rows_dict


class EmailValueTests(SimpleTestCase):
    nested = {
        'inputs': {'general_data_description': {'data_type': 'time series', 'private': True}},
        'outputs': [{'name': 'Capacity', 'unit': 'MW'}, {'name': 'Cost', 'unit': 'USD'}],
        'tags': ['a', 'b'],
        'empty': '',
    }

    def test_keys_are_formatted_labels_in_bold(self):
        html = str(email_value(self.nested))
        for label in ('Inputs', 'Outputs', 'General Data Description', 'Data Type', 'Tags'):
            self.assertRegex(html, rf'<td[^>]*font-weight:600[^>]*>{label}</td>')

    def test_no_bootstrap_classes_or_rem_sizes(self):
        html = str(email_value(self.nested))
        self.assertNotIn('class=', html)
        self.assertNotIn('rem', html)

    def test_one_font_size_everywhere(self):
        html = str(email_value(self.nested))
        self.assertEqual(set(re.findall(r'font-size:\s*(\d+)px', html)), {'12'})
        self.assertNotIn('font-size:0', html)

    def test_every_text_cell_sets_font_family(self):
        html = str(email_value(self.nested))
        tds = re.findall(r'<td[^>]*>', html)
        self.assertTrue(tds)
        self.assertTrue(all('font-family:' in td for td in tds))

    def test_booleans_are_plain_yes_no(self):
        html = str(email_value({'private': True, 'nda': False}))
        self.assertIn('>Yes<', html)
        self.assertIn('>No<', html)
        self.assertNotIn('badge', html)

    def test_list_of_dicts_uses_name_as_item_title_and_lists_other_keys(self):
        html = str(email_value([{'name': 'Capacity', 'unit': 'MW'}]))
        self.assertIn('Capacity', html)
        self.assertRegex(html, r'>Unit</td>')
        self.assertNotIn('>Name</td>', html)

    def test_empty_values_are_skipped_in_dicts_and_dash_for_scalar(self):
        self.assertNotIn('Empty', str(email_value({'empty': '', 'none': None, 'x': 'y'})))
        self.assertIn('—', str(email_value('')))

    def test_url_becomes_link_and_text_is_escaped(self):
        html = str(email_value({'link': 'https://example.org/x', 'note': '<script>x</script>'}))
        self.assertIn('<a href="https://example.org/x"', html)
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)

    def test_scalar_list_is_bulleted(self):
        html = str(email_value(['a', 'b']))
        self.assertEqual(html.count('<li'), 2)

    def test_depth_is_bounded(self):
        deep = 'leaf'
        for _ in range(20):
            deep = {'k': deep}
        self.assertIn('leaf', str(email_value(deep)))

    def test_filter_is_registered(self):
        out = Template('{% load email_tags %}{{ v|email_value }}').render(Context({'v': {'a_b': 1}}))
        self.assertIn('A B', out)

    def test_rows_dict_turns_section_rows_into_a_dict(self):
        self.assertEqual(rows_dict([('a', 1), ('b', 2)]), {'a': 1, 'b': 2})
