import io
import os
import tempfile

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from PIL import Image

from pipes.catalog.tests.factories import (
    make_catalog, make_catalog_item, make_group, make_master,
)


def png_file(name='logo.png'):
    buf = io.BytesIO()
    Image.new('RGB', (4, 4), 'red').save(buf, 'PNG')
    return ContentFile(buf.getvalue(), name=name)


class LogoModelTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        override = override_settings(MEDIA_ROOT=self.tmp.name)
        override.enable()
        self.addCleanup(override.disable)

    def exists(self, field):
        return os.path.exists(field.path)

    def test_new_rows_have_no_logo(self):
        catalog = make_catalog('C')
        group = make_group(catalog, 'G')
        item = make_catalog_item(catalog, make_master('M'))
        self.assertFalse(catalog.logo)
        self.assertFalse(group.logo)
        self.assertFalse(item.logo)
        self.assertFalse(item.pending_logo)

    def test_item_delete_removes_both_files(self):
        item = make_catalog_item(make_catalog('C'), make_master('M'))
        item.logo.save('a.png', png_file(), save=False)
        item.pending_logo.save('b.png', png_file(), save=False)
        item.save()
        paths = [item.logo.path, item.pending_logo.path]
        self.assertTrue(all(os.path.exists(p) for p in paths))
        with self.captureOnCommitCallbacks(execute=True):
            item.delete()
        self.assertFalse(any(os.path.exists(p) for p in paths))

    def test_group_delete_removes_file(self):
        group = make_group(make_catalog('C'), 'G')
        group.logo.save('a.png', png_file(), save=True)
        path = group.logo.path
        self.assertTrue(os.path.exists(path))
        with self.captureOnCommitCallbacks(execute=True):
            group.delete()
        self.assertFalse(os.path.exists(path))

    def test_catalog_delete_removes_catalog_group_and_item_files(self):
        catalog = make_catalog('C')
        group = make_group(catalog, 'G')
        item = make_catalog_item(catalog, make_master('M'), group=group)
        for obj in (catalog, group, item):
            obj.logo.save('a.png', png_file(), save=True)
        paths = [catalog.logo.path, group.logo.path, item.logo.path]
        self.assertTrue(all(os.path.exists(p) for p in paths))
        with self.captureOnCommitCallbacks(execute=True):
            catalog.delete()
        self.assertFalse(any(os.path.exists(p) for p in paths))

    def test_upload_path_is_under_model_name_and_unique(self):
        group = make_group(make_catalog('C'), 'G')
        group.logo.save('same.png', png_file(), save=True)
        first = group.logo.name
        group.logo.save('same.png', png_file(), save=True)
        self.assertTrue(first.startswith('cataloggroup/'))
        self.assertNotEqual(first, group.logo.name)
