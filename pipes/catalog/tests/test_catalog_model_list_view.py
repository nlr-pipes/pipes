from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import CatalogEntry
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog_model(name, type_val='Capacity Expansion', is_public=True, user=None):
    e = Entity.objects.create(family='default', kind='catalog_model', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name,
            'catalog_schema': 'default_catalog_model',
            'type': type_val,
            'description': f'Description of {name}',
            'requirements': {},
            'other': {},
        },
    )
    entry = CatalogEntry.objects.create(
        entity=e, entity_version=ev, catalog_version=1,
        is_public=is_public, published_by=user,
    )
    return e, ev, entry


class CatalogModelListViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 4)
        self.url = reverse('catalog_model_list')
        self.user = User.objects.create_user(username='u1', password='pass')

    def test_page_loads_anonymous(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_page_loads_authenticated(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_anonymous_sees_only_public_entries(self):
        _, _, pub = make_catalog_model('pub_model', is_public=True)
        _, _, priv = make_catalog_model('priv_model', is_public=False)
        response = self.client.get(self.url)
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(pub.pk, pks)
        self.assertNotIn(priv.pk, pks)

    def test_context_has_required_keys(self):
        make_catalog_model('m1', type_val='Capacity Expansion', is_public=True)
        make_catalog_model('m2', type_val='Production Cost', is_public=True)
        response = self.client.get(self.url)
        self.assertIn('entries', response.context)
        self.assertIn('all_types', response.context)
        self.assertIn('active_type', response.context)
        self.assertIn('total_count', response.context)
        self.assertIn('filtered_count', response.context)

    def test_all_types_contains_unique_types(self):
        make_catalog_model('m1', type_val='Capacity Expansion', is_public=True)
        make_catalog_model('m2', type_val='Production Cost', is_public=True)
        make_catalog_model('m3', type_val='Capacity Expansion', is_public=True)
        response = self.client.get(self.url)
        self.assertEqual(sorted(response.context['all_types']),
                         ['Capacity Expansion', 'Production Cost'])

    def test_type_filter_returns_only_matching_entries(self):
        _, _, cap = make_catalog_model('m1', type_val='Capacity Expansion', is_public=True)
        _, _, prod = make_catalog_model('m2', type_val='Production Cost', is_public=True)
        response = self.client.get(self.url + '?type=Capacity+Expansion')
        pks = [e.pk for e in response.context['entries']]
        self.assertIn(cap.pk, pks)
        self.assertNotIn(prod.pk, pks)
        self.assertEqual(response.context['active_type'], 'Capacity Expansion')

    def test_filtered_count_vs_total_count(self):
        make_catalog_model('m1', type_val='Capacity Expansion', is_public=True)
        make_catalog_model('m2', type_val='Production Cost', is_public=True)
        response = self.client.get(self.url + '?type=Capacity+Expansion')
        self.assertEqual(response.context['total_count'], 2)
        self.assertEqual(response.context['filtered_count'], 1)

    def test_no_type_filter_returns_all(self):
        make_catalog_model('m1', type_val='Capacity Expansion', is_public=True)
        make_catalog_model('m2', type_val='Production Cost', is_public=True)
        response = self.client.get(self.url)
        self.assertEqual(response.context['active_type'], None)
        self.assertEqual(response.context['filtered_count'], 2)

    def test_private_entry_visible_to_owner(self):
        e, ev, entry = make_catalog_model('private_m', is_public=False, user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=e.pk, role=self.admin_role,
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        pks = [e_.pk for e_ in response.context['entries']]
        self.assertIn(entry.pk, pks)

    def test_entries_ordered_alphabetically(self):
        make_catalog_model('zebra', is_public=True)
        make_catalog_model('apple', is_public=True)
        response = self.client.get(self.url)
        names = [e.entity_version.metadata['name'] for e in response.context['entries']]
        self.assertEqual(names, sorted(names))
