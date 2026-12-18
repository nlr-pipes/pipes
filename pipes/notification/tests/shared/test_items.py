from types import SimpleNamespace

from django.test import RequestFactory, SimpleTestCase

from pipes.notification.helpers.shared.items import item_detail_url, item_display_name


def _item(kind='catalog_model', pending=None, live=None, entity_name='Master', pk=7):
    return SimpleNamespace(
        pk=pk, entity=SimpleNamespace(kind=kind, name=entity_name),
        pending_metadata=pending, live_metadata=live, has_pending=pending is not None,
    )


class ItemDetailUrlTests(SimpleTestCase):
    def test_url_name_per_kind(self):
        request = RequestFactory().get('/', HTTP_HOST='pipes.test')
        self.assertEqual(item_detail_url(request, _item('catalog_model')), 'http://pipes.test/catalog/models/7/')
        self.assertEqual(item_detail_url(request, _item('catalog_dataset')), 'http://pipes.test/catalog/datasets/7/')


class ItemDisplayNameTests(SimpleTestCase):
    def test_pending_preferred_then_display_name_then_name_then_entity(self):
        self.assertEqual(item_display_name(_item(pending={'display_name': 'P', 'name': 'p'}, live={'name': 'L'})), 'P')
        self.assertEqual(item_display_name(_item(pending={'name': 'p'})), 'p')
        self.assertEqual(item_display_name(_item(live={'name': 'L'})), 'L')
        self.assertEqual(item_display_name(_item(live={})), 'Master')
        self.assertEqual(item_display_name(_item()), 'Master')
