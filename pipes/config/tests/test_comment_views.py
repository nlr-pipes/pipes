from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
from pipes.comments.models import Comment
from pipes.config.models import ConfigRecord
from pipes.family.models import Family


def _bind_user_to_config(user, config, role_name):
    role, _ = AccessRole.objects.get_or_create(name=role_name, defaults={'level': {
        'Viewer': 1, 'Contributor': 2, 'Editor': 3, 'Admin': 5
    }.get(role_name, 1)})
    group, _ = AccessGroup.objects.get_or_create(name=f'grp-{user.pk}-{role_name}')
    GroupMembership.objects.get_or_create(group=group, user=user, defaults={'role': role})
    ct = ContentType.objects.get_for_model(ConfigRecord)
    GroupResourceBinding.objects.get_or_create(group=group, content_type=ct, object_id=config.pk)


class ConfigCommentAddViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('contrib', 'c@test.com', 'pass')
        self.config = ConfigRecord.objects.create(
            name='Test', format='TOML', data='', status='DRAFT', created_by=self.user
        )
        _bind_user_to_config(self.user, self.config, 'Contributor')
        self.client.force_login(self.user)
        self.url = reverse('config_comment_add', kwargs={'pk': self.config.pk})

    def test_add_comment_creates_record(self):
        resp = self.client.post(self.url, {'comment_content': 'hello world'}, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Comment.objects.filter(object_id=self.config.pk, is_removed=False).count(), 1)

    def test_add_comment_requires_htmx_header(self):
        resp = self.client.post(self.url, {'comment_content': 'hello'})
        self.assertEqual(resp.status_code, 400)

    def test_add_comment_requires_contributor(self):
        viewer = User.objects.create_user('viewer', 'v@test.com', 'pass')
        _bind_user_to_config(viewer, self.config, 'Viewer')
        self.client.force_login(viewer)
        resp = self.client.post(self.url, {'comment_content': 'hello'}, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 403)

    def test_add_empty_comment_ignored(self):
        resp = self.client.post(self.url, {'comment_content': '   '}, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Comment.objects.filter(object_id=self.config.pk, is_removed=False).count(), 0)


class ConfigCommentDeleteViewTest(TestCase):
    def setUp(self):
        self.author = User.objects.create_user('author', 'a@test.com', 'pass')
        self.other = User.objects.create_user('other', 'o@test.com', 'pass')
        self.admin_user = User.objects.create_user('adm', 'adm@test.com', 'pass')
        self.config = ConfigRecord.objects.create(
            name='Test', format='TOML', data='', status='DRAFT', created_by=self.author
        )
        _bind_user_to_config(self.author, self.config, 'Contributor')
        _bind_user_to_config(self.other, self.config, 'Contributor')
        _bind_user_to_config(self.admin_user, self.config, 'Admin')
        ct = ContentType.objects.get_for_model(ConfigRecord)
        self.comment = Comment.objects.create(
            content='original', user=self.author,
            content_type=ct, object_id=self.config.pk
        )
        self.url = reverse('config_comment_delete', kwargs={'comment_pk': self.comment.pk})

    def test_author_can_delete(self):
        self.client.force_login(self.author)
        resp = self.client.post(self.url, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 200)
        self.comment.refresh_from_db()
        self.assertTrue(self.comment.is_removed)

    def test_admin_can_delete(self):
        self.client.force_login(self.admin_user)
        resp = self.client.post(self.url, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 200)
        self.comment.refresh_from_db()
        self.assertTrue(self.comment.is_removed)

    def test_other_contributor_cannot_delete(self):
        self.client.force_login(self.other)
        resp = self.client.post(self.url, HTTP_HX_REQUEST='true')
        self.assertEqual(resp.status_code, 403)
        self.comment.refresh_from_db()
        self.assertFalse(self.comment.is_removed)

    def test_delete_requires_htmx(self):
        self.client.force_login(self.author)
        resp = self.client.post(self.url)
        self.assertEqual(resp.status_code, 400)


class ConfigCommentSuperuserTest(TestCase):
    """A superuser with no binding at all posts on every config surface."""

    def setUp(self):
        self.owner = User.objects.create_user('owner', 'o@test.com', 'pass')
        self.su = User.objects.create_superuser('root', 'root@test.com', 'pass')
        self.client.force_login(self.su)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )

    def _config(self, context_kind):
        return ConfigRecord.objects.create(
            name=f'Cfg-{context_kind}', family='default', format='TOML', data='', status='DRAFT',
            created_by=self.owner, context_kind=context_kind,
        )

    def test_superuser_posts_and_page_offers_the_form(self):
        for context_kind, url_name in (
            ('project', 'myproject_config_record_update'),
            ('catalog_model', 'mycatalog_model_config_record_update'),
            ('catalog_dataset', 'mycatalog_dataset_config_record_update'),
        ):
            with self.subTest(context_kind=context_kind):
                config = self._config(context_kind)
                page = self.client.get(reverse(url_name, args=[config.pk]))
                self.assertEqual(page.status_code, 200)
                self.assertTrue(page.context['is_contributor'])
                self.assertContains(page, 'comment_content')
                resp = self.client.post(
                    reverse('config_comment_add', args=[config.pk]),
                    {'comment_content': 'from root'}, HTTP_HX_REQUEST='true')
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(
                    Comment.objects.filter(object_id=config.pk, user=self.su, is_removed=False).count(), 1)

    def test_actions_menu_hidden_when_it_would_be_empty(self):
        config = self._config('catalog_model')
        url = reverse('mycatalog_model_config_record_update', args=[config.pk])
        self.assertContains(self.client.get(url), 'dropdown-toggle')
        config.status = ConfigRecord.Status.SUBMITTED
        config.save()
        self.assertNotContains(self.client.get(url), 'dropdown-toggle')

    def test_back_button_links_to_the_list(self):
        config = self._config('catalog_model')
        resp = self.client.get(reverse('mycatalog_model_config_record_update', args=[config.pk]))
        self.assertContains(resp, f'href="{reverse("mycatalog_model_list")}" class="btn btn-sm btn-outline-secondary"')
