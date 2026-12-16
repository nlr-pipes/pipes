from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
from pipes.catalog.models import Catalog
from pipes.comments.models import Comment


def _bind_user_to_catalog(user, catalog, role_name):
    role, _ = AccessRole.objects.get_or_create(name=role_name, defaults={'level': {
        'Viewer': 1, 'Contributor': 2, 'Editor': 3, 'Admin': 5
    }.get(role_name, 1)})
    group, _ = AccessGroup.objects.get_or_create(name=f'cat-grp-{user.pk}-{role_name}')
    GroupMembership.objects.get_or_create(group=group, user=user, defaults={'role': role})
    ct = ContentType.objects.get_for_model(Catalog)
    GroupResourceBinding.objects.get_or_create(group=group, content_type=ct, object_id=catalog.pk)


def _make_catalog_comment(catalog, user, content='original'):
    ct = ContentType.objects.get_for_model(Catalog)
    return Comment.objects.create(
        content=content, user=user, content_type=ct, object_id=catalog.pk,
    )


class CatalogCommentAddViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('cu', 'cu@test.com', 'pass')
        self.catalog = Catalog.objects.create(name='Cat', is_public=False, created_by=self.user)
        _bind_user_to_catalog(self.user, self.catalog, 'Contributor')
        self.client.force_login(self.user)
        self.url = reverse('catalog_comment_add', kwargs={'pk': self.catalog.pk})

    def test_add_comment_creates_record(self):
        resp = self.client.post(self.url, {'comment_content': 'hello'}, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 200)
        ct = ContentType.objects.get_for_model(Catalog)
        self.assertEqual(Comment.objects.filter(content_type=ct, object_id=self.catalog.pk, is_removed=False).count(), 1)

    def test_add_requires_htmx(self):
        resp = self.client.post(self.url, {'comment_content': 'hello'})
        self.assertEqual(resp.status_code, 400)

    def test_add_requires_contributor(self):
        viewer = User.objects.create_user('cv', 'cv@test.com', 'pass')
        _bind_user_to_catalog(viewer, self.catalog, 'Viewer')
        self.client.force_login(viewer)
        resp = self.client.post(self.url, {'comment_content': 'hello'}, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 403)


class CatalogCommentSuperuserTest(TestCase):
    def test_superuser_posts_on_private_catalog_without_binding(self):
        owner = User.objects.create_user('own', 'own@test.com', 'pass')
        catalog = Catalog.objects.create(name='Hidden', is_public=False, created_by=owner)
        su = User.objects.create_superuser('root2', 'root2@test.com', 'pass')
        self.client.force_login(su)
        resp = self.client.post(
            reverse('catalog_comment_add', kwargs={'pk': catalog.pk}),
            {'comment_content': 'from root'}, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 200)
        ct = ContentType.objects.get_for_model(Catalog)
        self.assertEqual(
            Comment.objects.filter(content_type=ct, object_id=catalog.pk, user=su, is_removed=False).count(), 1)


class CatalogCommentEditViewTest(TestCase):
    def setUp(self):
        self.author = User.objects.create_user('ea', 'ea@test.com', 'pass')
        self.catalog = Catalog.objects.create(name='Cat2', is_public=False, created_by=self.author)
        _bind_user_to_catalog(self.author, self.catalog, 'Contributor')
        self.comment = _make_catalog_comment(self.catalog, self.author)
        self.client.force_login(self.author)
        self.url = lambda pk: reverse('catalog_comment_edit', kwargs={'comment_pk': pk})

    def test_author_can_edit(self):
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'updated'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.content, 'updated')
        self.assertIsNotNone(self.comment.updated_at)

    def test_non_author_cannot_edit(self):
        other = User.objects.create_user('ot', 'ot@test.com', 'pass')
        _bind_user_to_catalog(other, self.catalog, 'Admin')
        self.client.force_login(other)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'hijacked'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 403)

    def test_idor_wrong_content_type_returns_404(self):
        from pipes.config.models import ConfigRecord
        config = ConfigRecord.objects.create(
            name='Cfg', format='TOML', data='', status='DRAFT', created_by=self.author
        )
        ct = ContentType.objects.get_for_model(ConfigRecord)
        config_comment = Comment.objects.create(
            content='config comment', user=self.author,
            content_type=ct, object_id=config.pk,
        )
        resp = self.client.post(
            self.url(config_comment.pk),
            {'comment_content': 'hijacked'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 404)


class CatalogCommentDeleteViewTest(TestCase):
    def setUp(self):
        self.author = User.objects.create_user('da', 'da@test.com', 'pass')
        self.catalog = Catalog.objects.create(name='Cat3', is_public=False, created_by=self.author)
        _bind_user_to_catalog(self.author, self.catalog, 'Contributor')
        self.comment = _make_catalog_comment(self.catalog, self.author)
        self.url = lambda pk: reverse('catalog_comment_delete', kwargs={'comment_pk': pk})

    def test_superuser_can_delete(self):
        su = User.objects.create_superuser('su2', 'su2@test.com', 'pass')
        self.client.force_login(su)
        resp = self.client.post(self.url(self.comment.pk), HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 200)
        self.comment.refresh_from_db()
        self.assertTrue(self.comment.is_removed)

    def test_delete_requires_htmx(self):
        su = User.objects.create_superuser('su3', 'su3@test.com', 'pass')
        self.client.force_login(su)
        resp = self.client.post(self.url(self.comment.pk))
        self.assertEqual(resp.status_code, 400)
