from django.test import TestCase
from django.urls import reverse

from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_master, make_roles, make_user,
)


def live_meta(name, **extra):
    return {'name': name, 'description': 'd', **extra}


class CatalogViewTest(TestCase):
    """MyCatalog landing page: counts and recents come from live copies (ADR 0029 §10)."""

    def setUp(self):
        make_roles()
        self.url = reverse('mycatalog')
        self.user = make_user('u1')
        self.admin = make_user('admin')
        self.P = make_catalog('Pub', is_public=True, admin=self.admin)
        self.Q = make_catalog('Priv', is_public=False, admin=self.admin)

    def recent_pks(self, response, key='recent_catalog_models'):
        return [i.pk for i in response.context[key]]

    def test_page_loads_for_anonymous_and_logged_in(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_landing_counts_live_only(self):
        live = make_catalog_item(self.P, make_master('a'), 'version_curated',
                                 live=live_meta('a'), approved_public=True)
        make_catalog_item(self.P, make_master('pending-only'), 'curation_required',
                          pending=live_meta('pending-only'))
        make_catalog_item(self.P, make_master('archived'), 'version_curated',
                          live=live_meta('archived'), approved_public=True, archived=True)
        ds = make_catalog_item(
            self.P, make_master('d', kind='catalog_dataset'), 'version_curated',
            live=live_meta('d'), approved_public=True)
        for login in (None, self.user):
            if login:
                self.client.force_login(login)
            response = self.client.get(self.url)
            self.assertEqual(response.context['total_models'], 1)
            self.assertEqual(response.context['total_datasets'], 1)
            self.assertEqual(response.context['total_entries'], 2)
            self.assertEqual(self.recent_pks(response), [live.pk])
            self.assertEqual(self.recent_pks(response, 'recent_catalog_datasets'), [ds.pk])

    def test_recents_show_live_metadata_never_pending(self):
        make_catalog_item(self.P, make_master('m'), 'in_curation', live=live_meta('LiveName'),
                          pending=live_meta('PendingName'), approved_public=True)
        response = self.client.get(self.url)
        self.assertContains(response, 'LiveName')
        self.assertNotContains(response, 'PendingName')

    def test_anonymous_sees_only_approved_public_copies_in_public_catalogs(self):
        shown = make_catalog_item(self.P, make_master('pub'), 'version_curated',
                                  live=live_meta('pub'), approved_public=True)
        hidden = make_catalog_item(self.Q, make_master('priv'), 'version_curated',
                                   live=live_meta('priv'), approved_public=True)
        not_approved = make_catalog_item(self.P, make_master('na'), 'version_curated',
                                         live=live_meta('na'))
        pks = self.recent_pks(self.client.get(self.url))
        self.assertIn(shown.pk, pks)
        self.assertNotIn(hidden.pk, pks)
        self.assertNotIn(not_approved.pk, pks)

    def test_user_sees_private_catalog_copy_only_with_binding(self):
        item = make_catalog_item(self.Q, make_master('priv'), 'version_curated',
                                 live=live_meta('priv'))
        self.client.force_login(self.user)
        self.assertNotIn(item.pk, self.recent_pks(self.client.get(self.url)))
        bind(self.user, self.Q, 'Viewer')
        self.assertIn(item.pk, self.recent_pks(self.client.get(self.url)))

    def test_item_in_no_catalog_not_counted(self):
        from pipes.catalog.models import CatalogItem
        e = make_master('loose')
        CatalogItem.objects.create(entity=e, entity_version=e.current_version,
                                   live_metadata=live_meta('loose'))
        self.assertEqual(self.client.get(self.url).context['total_models'], 0)
