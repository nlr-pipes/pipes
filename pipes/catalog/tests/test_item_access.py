from django.test import TestCase

from pipes.catalog.helpers.item_access import describe_item_access
from pipes.catalog.models import CatalogItemStatus
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)

S = CatalogItemStatus


class DescribeItemAccessTests(TestCase):
    def setUp(self):
        make_roles()
        self.admin = make_user('admin')
        self.catalog = make_catalog('Cat', admin=self.admin)
        self.group = make_group(self.catalog, 'Section A')
        self.master = make_master('m1', owner=self.admin)
        self.item = make_catalog_item(self.catalog, self.master, group=self.group)

    def caps(self, access):
        return {c['label'].split(':')[0]: c['allowed'] for c in access['capabilities']}

    def test_section_curator_grant_and_capabilities(self):
        user = make_user('sectioncurator')
        membership = bind(user, self.group, 'Curator')
        access = describe_item_access(user, self.item, 'Model')
        self.assertEqual(access['grants'], [{
            'where': 'Section "Section A"', 'via': membership.group.name,
            'role': 'Curator', 'level': 4}])
        caps = self.caps(access)
        self.assertTrue(caps['Curate this item'])
        self.assertFalse(caps['Add, archive or remove items in this catalog'])
        self.assertFalse(access['is_superuser'])

    def test_creator_admin_on_catalog_and_master_can_curate(self):
        access = describe_item_access(self.admin, self.item, 'Model')
        wheres = {(g['where'], g['via'], g['role']) for g in access['grants']}
        self.assertIn(('Catalog "Cat"', 'Direct (creator)', 'Admin'), wheres)
        self.assertIn(('Model master', 'Direct (creator)', 'Admin'), wheres)
        caps = self.caps(access)
        self.assertTrue(caps['Curate this item'])
        self.assertTrue(caps['Add, archive or remove items in this catalog'])
        self.assertTrue(caps['Edit the model master version'])

    def test_section_admin_curates_its_items_but_not_the_catalog(self):
        user = make_user('sectionadmin')
        bind(user, self.group, 'Admin')
        caps = self.caps(describe_item_access(user, self.item, 'Model'))
        self.assertTrue(caps['Curate this item'])
        self.assertFalse(caps['Add, archive or remove items in this catalog'])
        other = make_catalog_item(self.catalog, make_master('m2'))
        access = describe_item_access(user, other, 'Model')
        self.assertFalse(self.caps(access)['Curate this item'])
        self.assertIn('Ungrouped Items section', access['capabilities'][0]['how'])

    def test_unbound_user_has_no_grants(self):
        access = describe_item_access(make_user('nobody'), self.item, 'Model')
        self.assertEqual(access['grants'], [])
        self.assertFalse(any(c['allowed'] for c in access['capabilities']))

    def test_superuser_flag_and_all_allowed(self):
        access = describe_item_access(make_user('root', superuser=True), self.item, 'Model')
        self.assertTrue(access['is_superuser'])
        self.assertTrue(all(c['allowed'] for c in access['capabilities']))
