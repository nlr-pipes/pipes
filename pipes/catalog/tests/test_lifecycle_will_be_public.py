from django.test import TestCase

from pipes.catalog.helpers import lifecycle
from pipes.catalog.models import CatalogItem
from pipes.catalog.tests.factories import bind, make_catalog, make_master, make_roles, make_user


class WillBePublicTests(TestCase):
    """`will_be_public` predicts what `curate` leaves `approved_public` as (ADR 0044)."""

    def setUp(self):
        make_roles()
        self.owner = make_user('wbp_owner')
        self.curator = make_user('wbp_curator')
        self.catalog = make_catalog('WBP')
        bind(self.curator, self.catalog, 'Curator')
        self.metadata = {'name': 'wbp', 'type': 'T', 'description': 'd'}

    def item(self, pre_approve=False, approved=False):
        master = make_master('wbp', owner=self.owner, metadata=self.metadata)
        item = lifecycle.add_to_catalog(self.catalog, master, self.owner, pre_approve_public=pre_approve)
        lifecycle.start_curation(item, self.curator)
        item = CatalogItem.objects.get(pk=item.pk)
        if approved:
            item.approved_public = True
            item.save()
        return item

    def outcome(self, item, **kw):
        """What curate really does."""
        fresh = lifecycle.curate(item, self.curator, version_name='v', **kw)
        return fresh.approved_public

    def test_private_item_is_not_public(self):
        item = self.item()
        self.assertFalse(lifecycle.will_be_public(item, agree=True, confirm_changes=True))

    def test_public_item_kept_public_only_with_agreement(self):
        item = self.item(approved=True)
        self.assertTrue(lifecycle.will_be_public(item, agree=True))
        self.assertFalse(lifecycle.will_be_public(item, agree=False))

    def test_pre_approval_unchanged_applies_without_boxes(self):
        item = self.item(pre_approve=True)
        self.assertTrue(lifecycle.will_be_public(item, agree=False))

    def test_pre_approval_changed_needs_both(self):
        item = self.item(pre_approve=True)
        item.pending_metadata = dict(item.pending_metadata, description='changed')
        item.save()
        self.assertFalse(lifecycle.will_be_public(item, agree=True, confirm_changes=False))
        self.assertFalse(lifecycle.will_be_public(item, agree=False, confirm_changes=True))
        self.assertTrue(lifecycle.will_be_public(item, agree=True, confirm_changes=True))

    def test_parity_with_curate_for_every_combination(self):
        for pre in (False, True):
            for approved in (False, True):
                for changed in (False, True):
                    for agree in (False, True):
                        for confirm in (False, True):
                            if pre and approved:
                                continue
                            with self.subTest(pre=pre, approved=approved, changed=changed, agree=agree, confirm=confirm):
                                item = self.item(pre_approve=pre, approved=approved)
                                if changed:
                                    item.pending_metadata = dict(item.pending_metadata, description='changed')
                                    item.save()
                                predicted = lifecycle.will_be_public(item, agree=agree, confirm_changes=confirm)
                                actual = self.outcome(item, agree_publication_disclaimer=agree,
                                                      confirm_pending_changes=confirm)
                                self.assertEqual(predicted, actual)
                                CatalogItem.objects.all().delete()
