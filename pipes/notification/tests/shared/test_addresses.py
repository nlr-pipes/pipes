from django.test import SimpleTestCase

from pipes.notification.helpers.shared.addresses import unique_addresses, valid_emails


class ValidEmailsTests(SimpleTestCase):
    def test_splits_on_semicolon_and_comma(self):
        self.assertEqual(valid_emails('a@x.org; b@x.org,c@x.org'), ['a@x.org', 'b@x.org', 'c@x.org'])

    def test_rejects_display_name_mailto_whitespace_and_newline(self):
        for bad in ('Name <a@x.org>', 'mailto:a@x.org', 'a b@x.org', 'a@x.org\nBcc: z@x.org'):
            self.assertEqual(valid_emails(bad), [], bad)

    def test_non_string_gives_empty(self):
        for bad in (None, 5, ['a@x.org'], {}, ''):
            self.assertEqual(valid_emails(bad), [])

    def test_lower_cases(self):
        self.assertEqual(valid_emails('A@X.org'), ['a@x.org'])


class UniqueAddressesTests(SimpleTestCase):
    def test_unique_is_case_insensitive_and_excludes(self):
        result = unique_addresses(['A@x.org', 'b@x.org', ''], ['a@X.org', 'c@x.org'], exclude=['B@x.org'])
        self.assertEqual(result, ['A@x.org', 'c@x.org'])
