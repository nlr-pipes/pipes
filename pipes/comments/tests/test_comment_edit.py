from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
from pipes.comments.models import Comment
from pipes.config.models import ConfigRecord


def _bind_user_to_config(user, config, role_name):
    role, _ = AccessRole.objects.get_or_create(name=role_name, defaults={'level': {
        'Viewer': 1, 'Contributor': 2, 'Editor': 3, 'Admin': 5
    }.get(role_name, 1)})
    group, _ = AccessGroup.objects.get_or_create(name=f'grp-edit-{user.pk}-{role_name}')
    GroupMembership.objects.get_or_create(group=group, user=user, defaults={'role': role})
    ct = ContentType.objects.get_for_model(ConfigRecord)
    GroupResourceBinding.objects.get_or_create(group=group, content_type=ct, object_id=config.pk)


def _make_comment(config, user, content='original text'):
    ct = ContentType.objects.get_for_model(ConfigRecord)
    return Comment.objects.create(
        content=content, user=user,
        content_type=ct, object_id=config.pk,
    )


class ConfigCommentEditViewTest(TestCase):
    def setUp(self):
        self.author = User.objects.create_user('author', 'a@test.com', 'pass')
        self.config = ConfigRecord.objects.create(
            name='Test', format='TOML', data='', status='DRAFT', created_by=self.author
        )
        _bind_user_to_config(self.author, self.config, 'Contributor')
        self.comment = _make_comment(self.config, self.author)
        self.url = lambda pk: reverse('config_comment_edit', kwargs={'comment_pk': pk})

    def test_author_can_edit(self):
        self.client.force_login(self.author)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'updated text'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.content, 'updated text')
        self.assertIsNotNone(self.comment.updated_at)

    def test_noop_save_does_not_set_updated_at(self):
        self.client.force_login(self.author)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'original text'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.comment.refresh_from_db()
        self.assertIsNone(self.comment.updated_at)

    def test_non_author_admin_cannot_edit(self):
        admin = User.objects.create_user('admin', 'ad@test.com', 'pass')
        _bind_user_to_config(admin, self.config, 'Admin')
        self.client.force_login(admin)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'hijacked'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 403)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.content, 'original text')

    def test_superuser_cannot_edit_others_comment(self):
        su = User.objects.create_superuser('su', 'su@test.com', 'pass')
        self.client.force_login(su)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'hijacked'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 403)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.content, 'original text')

    def test_author_demoted_to_viewer_cannot_edit(self):
        # Remove contributor binding, add viewer
        GroupResourceBinding.objects.filter(
            content_type=ContentType.objects.get_for_model(ConfigRecord),
            object_id=self.config.pk
        ).delete()
        _bind_user_to_config(self.author, self.config, 'Viewer')
        self.client.force_login(self.author)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'updated text'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 403)

    def test_empty_content_returns_error(self):
        self.client.force_login(self.author)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': '   '},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.content, 'original text')

    def test_over_length_returns_error(self):
        self.client.force_login(self.author)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'x' * 2001},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.content, 'original text')

    def test_missing_htmx_header_returns_400(self):
        self.client.force_login(self.author)
        resp = self.client.post(
            self.url(self.comment.pk),
            {'comment_content': 'updated'},
        )
        self.assertEqual(resp.status_code, 400)

    def test_idor_wrong_content_type_returns_404(self):
        # Create a Catalog comment with the same pk path as a config comment
        from pipes.catalog.models import Catalog
        catalog = Catalog.objects.create(name='Cat', created_by=self.author)
        ct = ContentType.objects.get_for_model(Catalog)
        catalog_comment = Comment.objects.create(
            content='catalog comment', user=self.author,
            content_type=ct, object_id=catalog.pk,
        )
        self.client.force_login(self.author)
        # Try to edit the catalog comment via the config edit endpoint
        resp = self.client.post(
            self.url(catalog_comment.pk),
            {'comment_content': 'hijacked'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 404)
        catalog_comment.refresh_from_db()
        self.assertEqual(catalog_comment.content, 'catalog comment')
