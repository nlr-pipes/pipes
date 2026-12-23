import re

from django.template import Context, Template
from django.test import SimpleTestCase, override_settings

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


class AutomaticEmailNoteTests(SimpleTestCase):
    """Every email ends with the same sign-off and the automatic-email note."""

    def render(self, tag):
        from django.template import Context, Template
        return Template('{% load email_tags %}{% ' + tag + ' %}').render(Context())

    @override_settings(PIPES_TEAM_EMAIL='team@example.org')
    def test_text_note_names_the_team_email(self):
        text = self.render('auto_note_text')
        self.assertIn('automatic email from PIPES', text)
        self.assertIn('do not reply', text)
        self.assertIn('the PIPES Team at team@example.org', text)

    @override_settings(PIPES_TEAM_EMAIL='')
    def test_without_a_team_email_the_note_still_reads_whole(self):
        text = self.render('auto_note_text')
        self.assertIn('contact the PIPES Team.', text)
        self.assertNotIn(' at ', text.split('questions')[1])

    @override_settings(PIPES_TEAM_EMAIL='team@example.org')
    def test_html_note_is_its_own_band_in_smaller_type_with_inline_styles(self):
        html = self.render('auto_note_html')
        self.assertIn('font-size:10px', html)
        self.assertIn('background-color:#f8f9fa', html)
        self.assertIn('team@example.org', html)
        self.assertNotIn('class=', html)

    @override_settings(PIPES_TEAM_EMAIL='<b>x</b>@example.org')
    def test_the_address_is_escaped(self):
        self.assertNotIn('<b>', self.render('auto_note_html'))

    def test_every_email_template_has_the_sign_off_and_the_note(self):
        import pathlib
        root = pathlib.Path(__file__).resolve().parents[2]
        bodies = list((root / 'notification/templates/notification').glob('*/*-body.txt'))
        bodies += list((root / 'accounts/templates').glob('*-email-body.txt'))
        bodies.append(root / 'notification/templates/notification/approval/public-approval.html')
        self.assertGreaterEqual(len(bodies), 8)
        for path in bodies:
            with self.subTest(path.name):
                text = path.read_text()
                self.assertIn('The PIPES Team', text)
                self.assertRegex(text, r'auto_note_(text|html)')
