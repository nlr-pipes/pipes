"""Lifecycle moves item logos with the metadata (ADR 0040 §4-§6)."""
import io
import os
import tempfile

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from PIL import Image

from pipes.catalog.helpers import lifecycle
from pipes.catalog.helpers.fingerprint import metadata_fingerprint
from pipes.catalog.helpers.lifecycle import TransitionError
from pipes.catalog.helpers.logo import LogoResult
from pipes.catalog.models import CatalogItem, CatalogItemStatus
from pipes.catalog.tests.factories import make_catalog, make_master, make_roles, make_user

S = CatalogItemStatus
LOGO_URL = 'https://example.com/logo.png'


def png_file(colour='red'):
    buf = io.BytesIO()
    Image.new('RGB', (4, 4), colour).save(buf, 'PNG')
    return ContentFile(buf.getvalue(), name='logo.png')


def fetched(url=LOGO_URL, colour='red'):
    return LogoResult(url, file=png_file(colour))


def build_url(path):
    return f'https://pipes.example{path}'


class LifecycleLogoTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        override = override_settings(MEDIA_ROOT=self.tmp.name)
        override.enable()
        self.addCleanup(override.disable)
        make_roles()
        self.user = make_user('cara')
        self.catalog = make_catalog('Cat')
        metadata = {'name': 'M1', 'type': 'Capacity Expansion', 'description': 'desc',
                    'requirements': {}, 'other': {}, 'logo_url': LOGO_URL,
                    'authors': [{'first_name': 'A', 'last_name': 'Author',
                                 'email': 'a@example.com', 'organization': 'NLR'}]}
        self.master = make_master('M1', metadata=metadata)

    # ---- helpers ----

    def exists(self, name):
        return bool(name) and os.path.exists(os.path.join(self.tmp.name, name))

    def add(self, logo=None, **kwargs):
        with self.captureOnCommitCallbacks(execute=True):
            return lifecycle.add_to_catalog(self.catalog, self.master, self.user, logo=logo, **kwargs)

    def run_(self, func, *args, **kwargs):
        with self.captureOnCommitCallbacks(execute=True):
            return func(*args, **kwargs)

    def in_curation(self, logo=None, **kwargs):
        item = self.add(logo=logo, **kwargs)
        return self.run_(lifecycle.start_curation, item, self.user)

    def curated(self, logo=None):
        return self.run_(lifecycle.curate, self.in_curation(logo=logo), self.user)

    def fresh(self, item):
        return CatalogItem.objects.get(pk=item.pk)

    # ---- add_to_catalog ----

    def test_add_with_logo_result_sets_pending_logo(self):
        item = self.add(logo=fetched())
        item = self.fresh(item)
        self.assertTrue(item.pending_logo)
        self.assertTrue(self.exists(item.pending_logo.name))
        self.assertFalse(item.logo)
        self.assertTrue(item.pending_logo.name.startswith(f'catalogitem/{item.pk}/'))

    def test_add_with_error_adds_item_and_records_history(self):
        item = self.add(logo=LogoResult(LOGO_URL, error='boom'))
        item = self.fresh(item)
        self.assertFalse(item.pending_logo)
        self.assertEqual(item.status, S.CURATION_REQUIRED)
        self.assertIn('Logo could not be loaded: boom', item.note)

    def test_add_without_logo_leaves_pending_logo_empty(self):
        item = self.fresh(self.add())
        self.assertFalse(item.pending_logo)
        self.assertNotIn('Logo', item.note)

    def test_add_race_integrity_error_writes_no_file(self):
        from unittest.mock import patch
        from django.db import IntegrityError
        with patch('pipes.catalog.helpers.lifecycle.CatalogItem.save',
                   side_effect=IntegrityError('dup')):
            with self.assertRaises(TransitionError):
                self.add(logo=fetched())
        stored = [f for _, _, files in os.walk(self.tmp.name) for f in files]
        self.assertEqual(stored, [])

    # ---- pull_in ----

    def test_pull_in_replaces_pending_logo_and_deletes_old_file(self):
        item = self.add(logo=fetched())
        old = self.fresh(item).pending_logo.name
        item = self.run_(lifecycle.pull_in, item, self.user, logo=fetched(colour='blue'))
        item = self.fresh(item)
        self.assertTrue(item.pending_logo)
        self.assertNotEqual(item.pending_logo.name, old)
        self.assertTrue(self.exists(item.pending_logo.name))
        self.assertFalse(self.exists(old))

    def test_pull_in_logo_none_keeps_pending_logo(self):
        item = self.add(logo=fetched())
        old = self.fresh(item).pending_logo.name
        item = self.run_(lifecycle.pull_in, item, self.user)
        item = self.fresh(item)
        self.assertEqual(item.pending_logo.name, old)
        self.assertTrue(self.exists(old))

    def test_pull_in_error_deletes_mismatched_pending_logo(self):
        item = self.add(logo=fetched())
        old = self.fresh(item).pending_logo.name
        item = self.run_(lifecycle.pull_in, item, self.user, logo=LogoResult(LOGO_URL, error='boom'))
        item = self.fresh(item)
        self.assertFalse(item.pending_logo)
        self.assertFalse(self.exists(old))
        self.assertIn('Logo could not be loaded: boom', item.note.splitlines()[-1])

    # ---- update_pending_metadata ----

    def test_update_pending_blank_logo_deletes_pending_logo(self):
        item = self.in_curation(logo=fetched())
        old = self.fresh(item).pending_logo.name
        metadata = {**item.pending_metadata, 'logo_url': ''}
        item = self.run_(lifecycle.update_pending_metadata, item, metadata, self.user,
                         logo=LogoResult(''))
        item = self.fresh(item)
        self.assertFalse(item.pending_logo)
        self.assertFalse(self.exists(old))
        self.assertEqual(item.pending_metadata['logo_url'], '')

    def test_update_pending_refused_writes_no_file(self):
        item = self.add()  # Curation Required: edits are refused
        with self.assertRaises(TransitionError):
            self.run_(lifecycle.update_pending_metadata, item, item.pending_metadata, self.user,
                      logo=fetched())
        self.assertFalse(self.fresh(item).pending_logo)
        stored = [f for _, _, files in os.walk(self.tmp.name) for f in files]
        self.assertEqual(stored, [])

    # ---- curate ----

    def test_curate_moves_pending_logo_to_live(self):
        item = self.curated(logo=fetched())
        previous_live = self.fresh(item).logo.name
        item = self.run_(lifecycle.pull_in, item, self.user, logo=fetched(colour='blue'))
        item = self.run_(lifecycle.start_curation, item, self.user)
        pending = self.fresh(item).pending_logo.name
        item = self.run_(lifecycle.curate, item, self.user)
        item = self.fresh(item)
        self.assertEqual(item.logo.name, pending)
        self.assertFalse(item.pending_logo)
        self.assertTrue(self.exists(pending))
        self.assertFalse(self.exists(previous_live))

    def test_curate_without_pending_logo_clears_live_logo(self):
        item = self.curated(logo=fetched())
        previous_live = self.fresh(item).logo.name
        item = self.run_(lifecycle.pull_in, item, self.user, logo=LogoResult(''))
        item = self.run_(lifecycle.start_curation, item, self.user)
        item = self.fresh(self.run_(lifecycle.curate, item, self.user))
        self.assertFalse(item.logo)
        self.assertFalse(self.exists(previous_live))

    # ---- withdraw_curation ----

    def test_withdraw_without_pending_moves_live_logo_back_to_pending(self):
        item = self.curated(logo=fetched())
        live = self.fresh(item).logo.name
        item = self.fresh(self.run_(lifecycle.withdraw_curation, item, self.user))
        self.assertFalse(item.logo)
        self.assertEqual(item.pending_logo.name, live)
        self.assertTrue(self.exists(live))

    def test_withdraw_with_pending_deletes_live_logo(self):
        item = self.curated(logo=fetched())
        live = self.fresh(item).logo.name
        item = self.run_(lifecycle.pull_in, item, self.user, logo=fetched(colour='blue'))
        pending = self.fresh(item).pending_logo.name
        item = self.fresh(self.run_(lifecycle.withdraw_curation, item, self.user))
        self.assertFalse(item.logo)
        self.assertEqual(item.pending_logo.name, pending)
        self.assertFalse(self.exists(live))
        self.assertTrue(self.exists(pending))

    def test_withdraw_then_curate_round_trip_keeps_logo(self):
        item = self.curated(logo=fetched())
        live = self.fresh(item).logo.name
        item = self.run_(lifecycle.withdraw_curation, item, self.user)
        item = self.run_(lifecycle.start_curation, item, self.user)
        item = self.fresh(self.run_(lifecycle.curate, item, self.user))
        self.assertEqual(item.logo.name, live)
        self.assertFalse(item.pending_logo)
        self.assertTrue(self.exists(live))

    # ---- discard_pending ----

    def test_discard_pending_deletes_pending_logo_file(self):
        item = self.curated(logo=fetched())
        live = self.fresh(item).logo.name
        item = self.run_(lifecycle.pull_in, item, self.user, logo=fetched(colour='blue'))
        pending = self.fresh(item).pending_logo.name
        item = self.fresh(self.run_(lifecycle.discard_pending, item, self.user, 'not needed'))
        self.assertFalse(item.pending_logo)
        self.assertFalse(self.exists(pending))
        self.assertEqual(item.logo.name, live)
        self.assertTrue(self.exists(live))

    # ---- reload_logo ----

    def test_reload_logo_requires_in_curation(self):
        item = self.add(logo=LogoResult(LOGO_URL, error='boom'))
        with self.assertRaises(TransitionError):
            self.run_(lifecycle.reload_logo, item, self.user, fetched())
        self.assertFalse(self.fresh(item).pending_logo)

    def test_reload_logo_requires_logo_url(self):
        item = self.in_curation()
        metadata = {**item.pending_metadata, 'logo_url': '  '}
        item = self.run_(lifecycle.update_pending_metadata, item, metadata, self.user)
        with self.assertRaises(TransitionError):
            self.run_(lifecycle.reload_logo, item, self.user, fetched())
        self.assertFalse(self.fresh(item).pending_logo)

    def test_reload_logo_sets_file(self):
        item = self.in_curation(logo=LogoResult(LOGO_URL, error='boom'))
        item = self.fresh(self.run_(lifecycle.reload_logo, item, self.user, fetched()))
        self.assertTrue(item.pending_logo)
        self.assertTrue(self.exists(item.pending_logo.name))
        self.assertIn('Logo reloaded', item.note.splitlines()[-1])

    def test_reload_logo_error_records_history(self):
        item = self.in_curation(logo=fetched())
        old = self.fresh(item).pending_logo.name
        item = self.fresh(self.run_(lifecycle.reload_logo, item, self.user,
                                    LogoResult(LOGO_URL, error='still down')))
        self.assertFalse(item.pending_logo)
        self.assertFalse(self.exists(old))
        self.assertIn('Logo could not be loaded: still down', item.note.splitlines()[-1])

    # ---- set_logo ----

    def test_set_logo_replaces_both_slots_at_any_status(self):
        item = self.add(logo=fetched())  # Curation Required, never started
        old = self.fresh(item).pending_logo.name
        item = self.fresh(self.run_(lifecycle.set_logo, item, self.user, png_file('green')))
        self.assertTrue(item.logo)
        self.assertEqual(item.logo.name != old, True)
        self.assertTrue(item.pending_logo)
        self.assertTrue(self.exists(item.logo.name))
        self.assertTrue(self.exists(item.pending_logo.name))
        self.assertFalse(self.exists(old))
        self.assertEqual(item.status, S.CURATION_REQUIRED)
        self.assertIn('Logo set', item.note.splitlines()[-1])

    def test_set_logo_leaves_metadata_and_fingerprints_alone(self):
        item = self.add(logo=fetched())
        before = (item.pending_metadata, item.pending_fingerprint)
        item = self.fresh(self.run_(lifecycle.set_logo, item, self.user, png_file('green')))
        self.assertEqual((item.pending_metadata, item.pending_fingerprint), before)

    def test_set_logo_on_curated_item_without_pending_sets_live_only(self):
        item = self.curated(logo=fetched())
        item = self.fresh(self.run_(lifecycle.set_logo, item, self.user, png_file('green')))
        self.assertTrue(item.live_logo)
        self.assertFalse(item.pending_logo)
        self.assertEqual(item.status, S.VERSION_CURATED)

    def test_set_logo_none_removes_everything(self):
        item = self.in_curation(logo=fetched())
        item = self.fresh(self.run_(lifecycle.set_logo, item, self.user, png_file()))
        names = [item.logo.name, item.pending_logo.name]
        item = self.fresh(self.run_(lifecycle.set_logo, item, self.user, None))
        self.assertFalse(item.logo)
        self.assertFalse(item.pending_logo)
        self.assertFalse(any(self.exists(n) for n in names))
        self.assertIn('Logo removed', item.note.splitlines()[-1])

    def test_set_logo_none_without_a_logo_is_refused(self):
        item = self.add()
        with self.assertRaises(TransitionError):
            self.run_(lifecycle.set_logo, item, self.user, None)

    def test_set_logo_refused_on_archived_item(self):
        item = self.add()
        item = self.run_(lifecycle.archive, item, self.user)
        with self.assertRaises(TransitionError):
            self.run_(lifecycle.set_logo, item, self.user, png_file())

    def test_set_logo_then_curate_keeps_it_live(self):
        item = self.in_curation(logo=fetched())
        item = self.run_(lifecycle.set_logo, item, self.user, png_file('green'))
        item = self.fresh(self.run_(lifecycle.curate, item, self.user))
        self.assertTrue(item.logo)
        self.assertTrue(self.exists(item.logo.name))
