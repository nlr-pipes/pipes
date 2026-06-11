from django.test import TestCase
from django.core.management import call_command
from pipes.family.models import Family, FamilyKind


class SyncFamiliesTest(TestCase):

    def test_sync_creates_default_family(self):
        call_command('sync_families')
        family = Family.objects.filter(name='default').first()
        self.assertIsNotNone(family)
        self.assertEqual(family.display_name, 'Default')
        self.assertIsNotNone(family.validator)

    def test_sync_creates_default_kinds(self):
        call_command('sync_families')
        kinds = list(FamilyKind.objects.filter(family='default').values_list('kind', flat=True))
        self.assertIn('project', kinds)
        self.assertIn('project_run', kinds)
        self.assertIn('model', kinds)

    def test_sync_creates_ifact_family(self):
        call_command('sync_families')
        family = Family.objects.filter(name='ifact').first()
        self.assertIsNotNone(family)
        self.assertEqual(family.display_name, 'IFACT')

    def test_sync_creates_ifact_kinds(self):
        call_command('sync_families')
        kinds = list(FamilyKind.objects.filter(family='ifact').values_list('kind', flat=True))
        self.assertIn('project', kinds)
        self.assertIn('model', kinds)

    def test_sync_is_idempotent(self):
        call_command('sync_families')
        call_command('sync_families')
        self.assertEqual(Family.objects.count(), 2)
        self.assertEqual(FamilyKind.objects.filter(family='default').count(), 7)
