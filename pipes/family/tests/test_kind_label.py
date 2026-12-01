from django.core.management import call_command
from django.test import TestCase

from pipes.family.utils import get_kind_label


class GetKindLabelFallbackTest(TestCase):
    def setUp(self):
        call_command('sync_families', verbosity=0)

    def test_registered_kind_uses_its_labels(self):
        self.assertEqual(get_kind_label('default', 'team'), 'Team')
        self.assertEqual(get_kind_label('default', 'team', plural=True), 'Teams')

    def test_missing_kind_singular_is_title_cased(self):
        self.assertEqual(get_kind_label('ifac', 'team'), 'Team')
        self.assertEqual(get_kind_label('nofamily', 'project_run'), 'Project Run')

    def test_missing_kind_plural_appends_s(self):
        self.assertEqual(get_kind_label('ifac', 'team', plural=True), 'Teams')
        self.assertEqual(get_kind_label('nofamily', 'project_run', plural=True), 'Project Runs')

    def test_missing_kind_plural_keeps_a_trailing_s(self):
        self.assertEqual(get_kind_label('nofamily', 'status', plural=True), 'Status')
        self.assertEqual(get_kind_label('nofamily', 'teams', plural=True), 'Teams')
