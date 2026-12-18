from django.test import SimpleTestCase

from pipes.notification.helpers.shared.item_contacts import item_contacts


class ItemContactsTests(SimpleTestCase):
    def test_owner_wins_over_teams_and_authors(self):
        meta = {'owner': {'email': 'o@x.org'}, 'teams': [{'contact': 't@x.org'}], 'authors': [{'email': 'a@x.org'}]}
        self.assertEqual(item_contacts(meta), ['o@x.org'])

    def test_owner_not_a_dict_is_ignored(self):
        meta = {'owner': 'o@x.org', 'teams': [{'contact': 't@x.org'}]}
        self.assertEqual(item_contacts(meta), ['t@x.org'])

    def test_teams_used_when_owner_missing_or_without_valid_email(self):
        self.assertEqual(item_contacts({'teams': [{'contact': 't@x.org'}]}), ['t@x.org'])
        meta = {'owner': {'email': 'not an email'}, 'teams': [{'contact': 't@x.org'}]}
        self.assertEqual(item_contacts(meta), ['t@x.org'])

    def test_authors_used_last_and_tiers_not_combined(self):
        self.assertEqual(item_contacts({'authors': [{'email': 'a@x.org'}, {'email': 'b@x.org'}]}), ['a@x.org', 'b@x.org'])
        meta = {'teams': [{'contact': 't@x.org'}], 'authors': [{'email': 'a@x.org'}]}
        self.assertEqual(item_contacts(meta), ['t@x.org'])

    def test_invalid_team_contact_falls_through_to_authors(self):
        meta = {'teams': [{'contact': 'Team <t@x.org>'}], 'authors': [{'email': 'a@x.org'}]}
        self.assertEqual(item_contacts(meta), ['a@x.org'])

    def test_none_and_empty_give_nothing(self):
        self.assertEqual(item_contacts(None), [])
        self.assertEqual(item_contacts({}), [])

    def test_result_is_deduplicated(self):
        meta = {'authors': [{'email': 'a@x.org'}, {'email': 'A@x.org'}]}
        self.assertEqual(item_contacts(meta), ['a@x.org'])
