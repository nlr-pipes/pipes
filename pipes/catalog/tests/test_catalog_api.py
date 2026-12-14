"""Read-only catalog REST API (ADR 0019, ADR 0029 §11): one row per per-catalog copy."""
from rest_framework.test import APITestCase

from pipes.catalog.models import CatalogItemStatus
from pipes.catalog.serializers import (
    CatalogDetailSerializer, CatalogGroupSerializer, CatalogItemFullSerializer,
    CatalogItemSlimSerializer, CatalogListSerializer,
)
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)

CURATED = CatalogItemStatus.PUBLISHED
REQUIRED = CatalogItemStatus.UNCURATED
IN_CURATION = CatalogItemStatus.IN_CURATION

ITEMS = '/api/catalog/items/'


def meta(name, **extra):
    d = {'name': name, 'description': f'{name} desc'}
    d.update(extra)
    return d


class ApiBase(APITestCase):
    def setUp(self):
        make_roles()
        self.admin = make_user('admin')
        self.viewer = make_user('viewer')
        self.catalog = make_catalog('Cat A', is_public=True, admin=self.admin)
        bind(self.viewer, self.catalog, 'Viewer')


class SerializerTests(ApiBase):
    def test_slim_and_full_fields(self):
        e = make_master('M1', owner=self.admin)
        item = make_catalog_item(self.catalog, e, status=CURATED, live=meta('M1'),
                                 pending=meta('M1 v2'))
        slim = CatalogItemSlimSerializer(item).data
        self.assertEqual(set(slim), {
            'id', 'catalog', 'kind', 'family', 'name', 'description', 'status',
            'approved_public', 'has_pending_update', 'created_at', 'logo'})
        self.assertEqual(slim['catalog'], {'id': self.catalog.pk, 'name': 'Cat A'})
        self.assertTrue(slim['has_pending_update'])
        full = CatalogItemFullSerializer(item).data
        self.assertEqual(set(full) - set(slim), {'note', 'group', 'metadata'})
        self.assertNotIn('pending_metadata', full)

    def test_status_only_row_falls_back_to_entity_name(self):
        e = make_master('Master Name', owner=self.admin)
        item = make_catalog_item(self.catalog, e, status=REQUIRED)
        slim = CatalogItemSlimSerializer(item).data
        self.assertEqual(slim['name'], 'Master Name')
        self.assertEqual(slim['description'], '')
        self.assertFalse(slim['has_pending_update'])
        self.assertIsNone(CatalogItemFullSerializer(item).data['metadata'])

    def test_catalog_serializers(self):
        group = make_group(self.catalog, 'G', order=2)
        self.assertEqual(set(CatalogGroupSerializer(group).data),
                         {'id', 'name', 'description', 'order'})
        self.assertIn('is_public', CatalogListSerializer(self.catalog).data)

    def test_item_count_counts_live_items_visible_to_caller(self):
        make_catalog_item(self.catalog, make_master('L', owner=self.admin),
                          status=CURATED, live=meta('L'))
        make_catalog_item(self.catalog, make_master('P', owner=self.admin), status=REQUIRED)

        class Req:
            user = self.viewer
        data = CatalogDetailSerializer(self.catalog, context={'request': Req}).data
        self.assertEqual(data['item_count'], 1)


class ItemListApiTests(ApiBase):
    def test_item_list_one_row_per_catalog_copy_with_catalog_field(self):
        other = make_catalog('Cat B', is_public=True, admin=self.admin)
        bind(self.viewer, other, 'Viewer')
        e = make_master('Shared', owner=self.admin)
        make_catalog_item(self.catalog, e, status=CURATED, live=meta('Shared'))
        make_catalog_item(other, e, status=CURATED, live=meta('Shared'))
        self.client.force_authenticate(self.viewer)
        rows = self.client.get(ITEMS).json()
        self.assertEqual(len(rows), 2)
        self.assertEqual({r['catalog']['name'] for r in rows}, {'Cat A', 'Cat B'})
        self.assertEqual({r['status'] for r in rows}, {'published'})

    def test_metadata_is_live_copy_never_pending(self):
        e = make_master('M', owner=self.admin)
        make_catalog_item(self.catalog, e, status=CURATED,
                          live=meta('Live', marker='LIVE'), pending=meta('Pend', marker='PEND'))
        self.client.force_authenticate(self.viewer)
        resp = self.client.get(ITEMS + '?full=true')
        row = resp.json()[0]
        self.assertEqual(row['metadata']['marker'], 'LIVE')
        self.assertEqual(row['name'], 'Live')
        self.assertTrue(row['has_pending_update'])
        self.assertNotIn('PEND', resp.content.decode())
        self.assertNotIn('pending_metadata', resp.content.decode())

    def test_status_only_row_has_null_metadata_for_bound_viewer(self):
        e = make_master('InProg', owner=self.admin)
        make_catalog_item(self.catalog, e, status=REQUIRED, pending=meta('InProg', marker='PEND'))
        self.client.force_authenticate(self.viewer)
        resp = self.client.get(ITEMS + '?full=true')
        rows = resp.json()
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]['metadata'])
        self.assertEqual(rows[0]['status'], 'uncurated')
        self.assertNotIn('PEND', resp.content.decode())

    def test_anonymous_sees_only_public_approved_live(self):
        shown = make_catalog_item(self.catalog, make_master('Shown', owner=self.admin),
                                  status=CURATED, live=meta('Shown'), approved_public=True)
        make_catalog_item(self.catalog, make_master('NotApproved', owner=self.admin),
                          status=CURATED, live=meta('NotApproved'))
        make_catalog_item(self.catalog, make_master('StatusOnly', owner=self.admin),
                          status=REQUIRED)
        private = make_catalog('Priv', is_public=False, admin=self.admin)
        make_catalog_item(private, make_master('Hidden', owner=self.admin),
                          status=CURATED, live=meta('Hidden'), approved_public=True)
        rows = self.client.get(ITEMS).json()
        self.assertEqual([r['id'] for r in rows], [shown.pk])

    def test_status_filter_new_values(self):
        make_catalog_item(self.catalog, make_master('A', owner=self.admin),
                          status=CURATED, live=meta('A'))
        make_catalog_item(self.catalog, make_master('B', owner=self.admin), status=REQUIRED)
        make_catalog_item(self.catalog, make_master('C', owner=self.admin), status=IN_CURATION)
        self.client.force_authenticate(self.viewer)
        for value, name in [('published', 'A'), ('uncurated', 'B'),
                            ('in_curation', 'C')]:
            rows = self.client.get(ITEMS + f'?status={value}').json()
            self.assertEqual([r['name'] for r in rows], [name], value)

    def test_invalid_status_400(self):
        self.client.force_authenticate(self.viewer)
        for url in (ITEMS + '?status=curated', ITEMS + '?status=curation_required',
                    f'/api/catalogs/{self.catalog.pk}/items/?status=version_curated'):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(resp.json()['error'], 'invalid_status')

    def test_q_search_ignores_pending(self):
        make_catalog_item(self.catalog, make_master('M', owner=self.admin), status=CURATED,
                          live=meta('Live one'), pending=meta('Zebra pending'))
        self.client.force_authenticate(self.viewer)
        self.assertEqual(len(self.client.get(ITEMS + '?q=live').json()), 1)
        self.assertEqual(self.client.get(ITEMS + '?q=zebra').json(), [])

    def test_kind_and_family_filters(self):
        make_catalog_item(self.catalog, make_master('M', owner=self.admin), status=CURATED,
                          live=meta('M'))
        make_catalog_item(self.catalog, make_master('D', kind='catalog_dataset', owner=self.admin),
                          status=CURATED, live=meta('D'))
        self.client.force_authenticate(self.viewer)
        self.assertEqual(len(self.client.get(ITEMS + '?kind=catalog_dataset').json()), 1)
        self.assertEqual(self.client.get(ITEMS + '?family=nonexistent').json(), [])
        self.assertEqual(self.client.get(ITEMS + '?kind=bogus').status_code, 400)


class CatalogItemsApiTests(ApiBase):
    def test_catalog_items_endpoint_group_field_from_fk(self):
        group = make_group(self.catalog, 'Grp', order=3)
        make_catalog_item(self.catalog, make_master('G', owner=self.admin), status=CURATED,
                          live=meta('G'), group=group)
        make_catalog_item(self.catalog, make_master('U', owner=self.admin), status=CURATED,
                          live=meta('U'))
        other = make_catalog('Other', is_public=True, admin=self.admin)
        make_catalog_item(other, make_master('O', owner=self.admin), status=CURATED,
                          live=meta('O'))
        self.client.force_authenticate(self.viewer)
        data = self.client.get(f'/api/catalogs/{self.catalog.pk}/items/').json()
        by_name = {r['name']: r for r in data['items']}
        self.assertEqual(set(by_name), {'G', 'U'})
        self.assertEqual(by_name['G']['group'],
                         {'id': group.pk, 'name': 'Grp', 'description': '', 'order': 3})
        self.assertIsNone(by_name['U']['group'])
        self.assertEqual(by_name['G']['catalog']['id'], self.catalog.pk)

    def test_catalog_items_status_filter_and_full(self):
        make_catalog_item(self.catalog, make_master('A', owner=self.admin), status=CURATED,
                          live=meta('A', marker='X'))
        make_catalog_item(self.catalog, make_master('B', owner=self.admin), status=REQUIRED)
        self.client.force_authenticate(self.viewer)
        data = self.client.get(
            f'/api/catalogs/{self.catalog.pk}/items/?status=uncurated&full=true').json()
        self.assertEqual([r['name'] for r in data['items']], ['B'])
        self.assertIsNone(data['items'][0]['metadata'])

    def test_catalog_detail_item_count_and_errors(self):
        make_catalog_item(self.catalog, make_master('A', owner=self.admin), status=CURATED,
                          live=meta('A'))
        make_catalog_item(self.catalog, make_master('B', owner=self.admin), status=REQUIRED)
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.get(f'/api/catalogs/{self.catalog.pk}/').json()['item_count'], 1)
        self.assertEqual(self.client.get('/api/catalogs/99999/').status_code, 404)
        private = make_catalog('Priv', admin=self.admin)
        self.assertEqual(self.client.get(f'/api/catalogs/{private.pk}/').status_code, 403)
        self.assertEqual(self.client.get(f'/api/catalogs/{private.pk}/items/').status_code, 403)

    def test_catalog_list_family_filter(self):
        make_catalog_item(self.catalog, make_master('A', owner=self.admin), status=CURATED,
                          live=meta('A'))
        self.client.force_authenticate(self.viewer)
        names = [c['name'] for c in self.client.get('/api/catalogs/?family=default').json()]
        self.assertEqual(names, ['Cat A'])
        self.assertEqual(self.client.get('/api/catalogs/?family=nope').json(), [])


class ItemDetailApiTests(ApiBase):
    def test_detail_returns_full_live_copy(self):
        item = make_catalog_item(self.catalog, make_master('A', owner=self.admin),
                                 status=CURATED, live=meta('A', marker='L'),
                                 pending=meta('A2', marker='PEND'))
        self.client.force_authenticate(self.viewer)
        resp = self.client.get(f'{ITEMS}{item.pk}/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['metadata']['marker'], 'L')
        self.assertNotIn('PEND', resp.content.decode())

    def test_detail_404_for_item_user_cannot_see(self):
        private = make_catalog('Priv', admin=self.admin)
        item = make_catalog_item(private, make_master('S', owner=self.admin),
                                 status=CURATED, live=meta('S'))
        status_only = make_catalog_item(self.catalog, make_master('P', owner=self.admin),
                                        status=REQUIRED)
        archived = make_catalog_item(self.catalog, make_master('Z', owner=self.admin),
                                     status=CURATED, live=meta('Z'), archived=True)
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.client.get(f'{ITEMS}{item.pk}/').status_code, 404)
        self.assertEqual(self.client.get(f'{ITEMS}{archived.pk}/').status_code, 404)
        self.assertEqual(self.client.get(f'{ITEMS}99999/').status_code, 404)
        self.assertEqual(self.client.get(f'{ITEMS}{status_only.pk}/').status_code, 200)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(f'{ITEMS}{status_only.pk}/').status_code, 404)


class LogoApiTests(ApiBase):
    def _with_logo(self, item, name='catalogitem/1/live.png', pending=None):
        item.logo.name = name
        if pending:
            item.pending_logo.name = pending
        item.save()
        return item

    def test_item_logo_present_for_live_item(self):
        item = self._with_logo(make_catalog_item(
            self.catalog, make_master('A', owner=self.admin), status=CURATED, live=meta('A')))
        self.client.force_authenticate(self.viewer)
        logo = self.client.get(f'{ITEMS}{item.pk}/').json()['logo']
        self.assertTrue(logo.startswith('http'))
        self.assertTrue(logo.endswith('catalogitem/1/live.png'))

    def test_item_logo_null_without_logo(self):
        item = make_catalog_item(self.catalog, make_master('A', owner=self.admin),
                                 status=CURATED, live=meta('A'))
        self.client.force_authenticate(self.viewer)
        self.assertIsNone(self.client.get(f'{ITEMS}{item.pk}/').json()['logo'])

    def test_status_only_row_has_null_logo(self):
        item = self._with_logo(make_catalog_item(
            self.catalog, make_master('P', owner=self.admin), status=REQUIRED))
        self.client.force_authenticate(self.viewer)
        data = self.client.get(f'{ITEMS}{item.pk}/').json()
        self.assertIsNone(data['metadata'])
        self.assertIsNone(data['logo'])

    def test_pending_logo_never_in_response(self):
        item = self._with_logo(make_catalog_item(
            self.catalog, make_master('A', owner=self.admin), status=CURATED,
            live=meta('A'), pending=meta('A2')), pending='catalogitem/1/PENDINGFILE.png')
        self.client.force_authenticate(self.admin)
        for url in (f'{ITEMS}{item.pk}/', ITEMS, f'/api/catalogs/{self.catalog.pk}/items/'):
            self.assertNotIn('PENDINGFILE', self.client.get(url).content.decode())

    def test_catalog_list_and_detail_include_logo(self):
        self.catalog.logo.name = 'catalog/1/c.png'
        self.catalog.save()
        self.client.force_authenticate(self.viewer)
        listed = self.client.get('/api/catalogs/').json()
        self.assertTrue(listed[0]['logo'].endswith('catalog/1/c.png'))
        self.assertTrue(listed[0]['logo'].startswith('http'))
        detail = self.client.get(f'/api/catalogs/{self.catalog.pk}/').json()
        self.assertTrue(detail['logo'].endswith('catalog/1/c.png'))

    def test_anonymous_item_detail_logo_for_approved_item(self):
        item = self._with_logo(make_catalog_item(
            self.catalog, make_master('A', owner=self.admin), status=CURATED,
            live=meta('A'), approved_public=True))
        resp = self.client.get(f'{ITEMS}{item.pk}/')
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()['logo'].endswith('catalogitem/1/live.png'))

    def test_serializer_without_request_gives_storage_url(self):
        item = self._with_logo(make_catalog_item(
            self.catalog, make_master('A', owner=self.admin), status=CURATED, live=meta('A')))
        self.assertTrue(CatalogItemSlimSerializer(item).data['logo'].endswith('live.png'))


class AccessTierTests(ApiBase):
    def setUp(self):
        super().setUp()
        self.private = make_catalog('Priv', is_public=False, admin=self.admin)
        self.private_status_only = make_catalog_item(
            self.private, make_master('PS', owner=self.admin), status=REQUIRED)
        self.pub_status_only = make_catalog_item(
            self.catalog, make_master('PubS', owner=self.admin), status=REQUIRED)
        self.approved = make_catalog_item(
            self.catalog, make_master('Appr', owner=self.admin), status=CURATED,
            live=meta('Appr'), approved_public=True)
        self.unapproved = make_catalog_item(
            self.catalog, make_master('Unappr', owner=self.admin), status=CURATED,
            live=meta('Unappr'))

    def test_catalog_list_visibility(self):
        names = lambda: [c['name'] for c in self.client.get('/api/catalogs/').json()]
        self.assertEqual(names(), ['Cat A'])
        outsider = make_user('outsider')
        self.client.force_authenticate(outsider)
        self.assertEqual(names(), ['Cat A'])
        self.assertNotIn('Priv', names())
        bound = make_user('bound')
        bind(bound, self.private, 'Viewer')
        self.client.force_authenticate(bound)
        self.assertIn('Priv', names())
        row = self.client.get('/api/catalogs/').json()[0]
        self.assertEqual(set(row), {'id', 'name', 'description', 'is_public', 'created_at', 'logo'})

    def test_anonymous_item_detail(self):
        self.assertEqual(self.client.get(f'{ITEMS}{self.approved.pk}/').status_code, 200)
        self.assertEqual(self.client.get(f'{ITEMS}{self.unapproved.pk}/').status_code, 404)
        hidden = make_catalog_item(self.private, make_master('H', owner=self.admin),
                                   status=CURATED, live=meta('H'), approved_public=True)
        self.assertEqual(self.client.get(f'{ITEMS}{hidden.pk}/').status_code, 404)

    def test_anonymous_catalog_items(self):
        data = self.client.get(f'/api/catalogs/{self.catalog.pk}/items/').json()
        self.assertEqual([r['id'] for r in data['items']], [self.approved.pk])
        resp = self.client.get(f'/api/catalogs/{self.private.pk}/items/')
        self.assertEqual(resp.status_code, 403)

    def test_superuser_sees_unbound_status_only_row(self):
        su = make_user('root', superuser=True)
        self.client.force_authenticate(su)
        rows = self.client.get(ITEMS + '?status=uncurated').json()
        self.assertIn(self.private_status_only.pk, [r['id'] for r in rows])

    def test_unbound_user_sees_no_status_only_rows_on_public_catalog(self):
        self.client.force_authenticate(make_user('outsider'))
        ids = [r['id'] for r in self.client.get(ITEMS).json()]
        self.assertNotIn(self.pub_status_only.pk, ids)
        self.assertNotIn(self.private_status_only.pk, ids)

    def test_note_hidden_from_anonymous(self):
        self.approved.note = '2026-01-01 10:00 · curator@example.com · approved'
        self.approved.save()
        resp = self.client.get(f'{ITEMS}{self.approved.pk}/')
        self.assertIsNone(resp.json()['note'])
        self.assertNotIn('curator@example.com', resp.content.decode())
        rows = self.client.get(ITEMS + '?full=true').json()
        self.assertTrue(all(r['note'] is None for r in rows))

    def note_for(self, user):
        self.approved.note = 'history line'
        self.approved.save()
        self.client.force_authenticate(user)
        detail = self.client.get(f'{ITEMS}{self.approved.pk}/').json()['note']
        rows = self.client.get(ITEMS + '?full=true').json()
        listed = next(r['note'] for r in rows if r['id'] == self.approved.pk)
        self.assertEqual(detail, listed)
        return detail

    def test_note_hidden_from_plain_bound_viewer(self):
        # Ruling F1: history names curators and holds comments, so it follows can_see_pending.
        self.assertIsNone(self.note_for(self.viewer))

    def test_note_hidden_from_logged_in_viewer_of_public_catalog(self):
        self.assertIsNone(self.note_for(make_user('outsider')))

    def test_note_shown_to_curator(self):
        curator = make_user('curator')
        bind(curator, self.catalog, 'Curator')
        self.assertEqual(self.note_for(curator), 'history line')

    def test_note_shown_to_catalog_admin(self):
        self.assertEqual(self.note_for(self.admin), 'history line')

    def test_note_shown_to_superuser(self):
        self.assertEqual(self.note_for(make_user('root', superuser=True)), 'history line')

    def test_note_check_does_not_grow_queries_per_row(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        self.client.force_authenticate(self.viewer)
        self.client.get(ITEMS + '?full=true')
        with CaptureQueriesContext(connection) as one:
            self.client.get(ITEMS + '?full=true')
        for i in range(4):
            make_catalog_item(self.catalog, make_master(f'Extra{i}', owner=self.admin),
                              status=CURATED, live=meta(f'Extra{i}'))
        with CaptureQueriesContext(connection) as many:
            self.client.get(ITEMS + '?full=true')
        self.assertEqual(len(one.captured_queries), len(many.captured_queries))

    def test_error_json_shape(self):
        self.client.force_authenticate(self.viewer)
        cases = [
            (f'{ITEMS}99999/', 404, 'not_found'),
            ('/api/catalogs/99999/', 404, 'not_found'),
            ('/api/catalogs/99999/items/', 404, 'not_found'),
            (f'/api/catalogs/{self.private.pk}/', 403, 'forbidden'),
            (f'/api/catalogs/{self.private.pk}/items/', 403, 'forbidden'),
            (ITEMS + '?kind=bogus', 400, 'invalid_kind'),
            (ITEMS + '?status=bogus', 400, 'invalid_status'),
        ]
        for url, code, error in cases:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, code, url)
            body = resp.json()
            self.assertEqual(body['error'], error, url)
            self.assertTrue(body['message'], url)

    def test_response_shapes(self):
        self.client.force_authenticate(self.viewer)
        data = self.client.get(f'/api/catalogs/{self.catalog.pk}/items/').json()
        self.assertNotIn('item_count', data)
        self.assertNotIn('groups', data)
        detail = self.client.get(f'/api/catalogs/{self.catalog.pk}/').json()
        self.assertIn('groups', detail)
        self.assertIn('item_count', detail)
        self.assertNotIn('items', detail)
        slim = self.client.get(ITEMS).json()[0]
        self.assertNotIn('metadata', slim)
        self.assertEqual(set(slim), set(CatalogItemSlimSerializer.Meta.fields))
        full = self.client.get(ITEMS + '?full=true').json()[0]
        self.assertEqual(set(full), set(CatalogItemFullSerializer.Meta.fields))


class SwaggerTests(APITestCase):
    def test_swagger_schema_generates(self):
        resp = self.client.get('/api/schema/')
        self.assertEqual(resp.status_code, 200)
