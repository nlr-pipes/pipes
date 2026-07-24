from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogItem
from pipes.catalog.utils import get_visible_catalog_items
from pipes.domain.models import Entity, EntityVersion


def make_item(name='test', status=CatalogItem.Status.UNCURATED, user=None):
    e = Entity.objects.create(family='default', kind='catalog_model', name=name, created_by=user)
    ev = EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'type': 'Capacity Expansion', 'description': 'desc',
                  'requirements': {}, 'other': {}},
    )
    return CatalogItem.objects.create(entity=e, entity_version=ev, status=status, created_by=user)


def make_public_catalog(items):
    cat = Catalog.objects.create(name='Public', is_public=True)
    cat.items.set(items)
    return cat


class CatalogItemStatusFieldTest(TestCase):

    def test_default_status_is_uncurated(self):
        e = Entity.objects.create(family='default', kind='catalog_model', name='x')
        ev = EntityVersion.objects.create(entity=e, version=1, is_current=True, metadata={})
        item = CatalogItem.objects.create(entity=e, entity_version=ev)
        self.assertEqual(item.status, CatalogItem.Status.UNCURATED)

    def test_can_set_in_curation(self):
        item = make_item(status=CatalogItem.Status.IN_CURATION)
        item.refresh_from_db()
        self.assertEqual(item.status, CatalogItem.Status.IN_CURATION)

    def test_can_set_curated(self):
        item = make_item(status=CatalogItem.Status.CURATED)
        item.refresh_from_db()
        self.assertEqual(item.status, CatalogItem.Status.CURATED)


class GetVisibleCatalogItemsCuratedOnlyTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username='viewer', password='pass')
        self.curated = make_item('curated', status=CatalogItem.Status.CURATED)
        self.pending = make_item('pending', status=CatalogItem.Status.UNCURATED)
        self.in_curation = make_item('in_curation', status=CatalogItem.Status.IN_CURATION)
        make_public_catalog([self.curated, self.pending, self.in_curation])

    def test_curated_only_true_hides_noncurated(self):
        qs = get_visible_catalog_items(self.user, 'catalog_model', curated_only=True)
        pks = list(qs.values_list('pk', flat=True))
        self.assertIn(self.curated.pk, pks)
        self.assertNotIn(self.pending.pk, pks)
        self.assertNotIn(self.in_curation.pk, pks)

    def test_curated_only_false_shows_all(self):
        qs = get_visible_catalog_items(self.user, 'catalog_model', curated_only=False)
        pks = list(qs.values_list('pk', flat=True))
        self.assertIn(self.curated.pk, pks)
        self.assertIn(self.pending.pk, pks)
        self.assertIn(self.in_curation.pk, pks)

    def test_default_is_curated_only(self):
        qs = get_visible_catalog_items(self.user, 'catalog_model')
        pks = list(qs.values_list('pk', flat=True))
        self.assertIn(self.curated.pk, pks)
        self.assertNotIn(self.pending.pk, pks)

    def test_anonymous_user_sees_only_curated(self):
        from django.contrib.auth.models import AnonymousUser
        anon = AnonymousUser()
        qs = get_visible_catalog_items(anon, 'catalog_model')
        pks = list(qs.values_list('pk', flat=True))
        self.assertIn(self.curated.pk, pks)
        self.assertNotIn(self.pending.pk, pks)

    def test_non_admin_cannot_see_uncurated_in_browse(self):
        """Non-admin authenticated users should only see curated items in CatalogBrowseView."""
        from django.urls import reverse
        catalog = make_public_catalog([self.curated, self.pending])
        self.client.force_login(self.user)
        response = self.client.get(reverse('catalog_browse', kwargs={'pk': catalog.pk}))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn(self.curated.entity_version.metadata['name'], content)
        self.assertNotIn(self.pending.entity_version.metadata['name'], content)


class CatalogItemEditViewTest(TestCase):

    def setUp(self):
        self.admin_role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
        self.viewer_role, _ = AccessRole.objects.get_or_create(name='Viewer', defaults={'level': 1})
        self.admin_user = User.objects.create_user(username='admin', password='pass')
        self.viewer_user = User.objects.create_user(username='viewer', password='pass')

        e = Entity.objects.create(family='default', kind='catalog_model', name='test_model',
                                  created_by=self.admin_user)
        self.ev = EntityVersion.objects.create(
            entity=e, version=1, is_current=True,
            metadata={'name': 'test_model', 'type': 'Capacity Expansion',
                      'description': 'old desc', 'requirements': {}, 'other': {}},
        )
        self.item = CatalogItem.objects.create(
            entity=e, entity_version=self.ev,
            status=CatalogItem.Status.UNCURATED, created_by=self.admin_user,
        )
        cat = Catalog.objects.create(name='C', is_public=False, created_by=self.admin_user)
        cat.items.add(self.item)
        ct_entity = ContentType.objects.get_for_model(Entity)
        # Bind admin_user as Admin on the Entity — get_user_role_on_catalog_item checks URB on Entity.
        UserResourceBinding.objects.get_or_create(
            user=self.admin_user, content_type=ct_entity, object_id=e.pk,
            defaults={'role': self.admin_role},
        )
        UserResourceBinding.objects.get_or_create(
            user=self.viewer_user, content_type=ct_entity, object_id=e.pk,
            defaults={'role': self.viewer_role},
        )
        self.model_edit_url = reverse('catalog_model_edit', kwargs={'pk': self.item.pk})

    def test_login_required(self):
        response = self.client.get(self.model_edit_url)
        self.assertEqual(response.status_code, 302)

    def test_non_admin_gets_403(self):
        self.client.force_login(self.viewer_user)
        response = self.client.get(self.model_edit_url)
        self.assertEqual(response.status_code, 403)

    def test_admin_can_get_edit_page(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.model_edit_url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('entry', response.context)

    def test_post_updates_status(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(self.model_edit_url, {
            'status': CatalogItem.Status.CURATED,
            'note': 'looks good',
            'name': 'test_model',
            'type': 'Capacity Expansion',
            'description': 'old desc',
        })
        self.assertEqual(response.status_code, 302)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, CatalogItem.Status.CURATED)
        self.assertEqual(self.item.note, 'looks good')

    def test_post_updates_metadata_in_place(self):
        self.client.force_login(self.admin_user)
        ev_pk_before = self.ev.pk
        self.client.post(self.model_edit_url, {
            'status': CatalogItem.Status.IN_CURATION,
            'note': '',
            'name': 'test_model',
            'type': 'Capacity Expansion',
            'description': 'new description',
        })
        self.ev.refresh_from_db()
        self.assertEqual(self.ev.pk, ev_pk_before)  # same row, not a new version
        self.assertEqual(self.ev.metadata['description'], 'new description')

    def test_post_invalid_status_rejected(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(self.model_edit_url, {
            'status': 'bad_value',
            'note': '',
            'name': 'test_model',
            'type': 'Capacity Expansion',
            'description': 'desc',
        })
        self.assertEqual(response.status_code, 200)  # re-renders form with error
