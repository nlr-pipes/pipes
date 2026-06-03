from django.test import TestCase
from pipes.family.models import FamilyValidator
from django.core.management import call_command


class SyncValidatorsTest(TestCase):

    def test_sync_creates_default_entry(self):
        call_command('sync_validators')
        entry = FamilyValidator.objects.filter(family='default').first()
        self.assertIsNotNone(entry)
        self.assertEqual(entry.display_name, 'Default')
        self.assertTrue(entry.is_builtin)
        self.assertIsInstance(entry.entities, list)
        self.assertTrue(len(entry.entities) > 0)
        kinds = [e['kind'] for e in entry.entities]
        self.assertIn('project', kinds)

    def test_sync_creates_ifact_entry(self):
        call_command('sync_validators')
        entry = FamilyValidator.objects.filter(family='ifact').first()
        self.assertIsNotNone(entry)
        self.assertFalse(entry.is_builtin)
        kinds = [e['kind'] for e in entry.entities]
        self.assertIn('usecase', kinds)

    def test_sync_is_idempotent(self):
        call_command('sync_validators')
        call_command('sync_validators')
        self.assertEqual(FamilyValidator.objects.count(), 2)
