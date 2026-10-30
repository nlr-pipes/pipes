from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding,
)
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogItem
from pipes.catalog.utils import get_or_create_curator_group, user_can_curate
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog(name, is_public=False, user=None):
    return Catalog.objects.create(name=name, is_public=is_public, created_by=user)


def bind_user_as_admin(user, catalog):
    admin_role = make_role('Admin', 5)
    ct = ContentType.objects.get_for_model(Catalog)
    UserResourceBinding.objects.get_or_create(
        user=user, content_type=ct, object_id=catalog.pk,
        defaults={'role': admin_role},
    )


def make_catalog_item(name, kind='catalog_model', user=None):
    e = Entity.objects.create(family='default', kind=kind, name=name, created_by=user)
    ev = EntityVersion.objects.create(entity=e, version=1, is_current=True, metadata={'name': name})
    return CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user,
                                      status=CatalogItem.Status.UNCURATED)


class UserCanCurateTest(TestCase):
    """Exact-match semantics: Admin alone — even on the catalog itself —
    never satisfies curation permission. Only an explicit Curator
    GroupMembership bound to that catalog does (see ADR 0020 §1/§3)."""

    def setUp(self):
        make_role('Curator', 4)
        make_role('Admin', 5)
        self.catalog = make_catalog('Cat A')
        self.other_catalog = make_catalog('Cat B')
        self.user = User.objects.create_user(username='u1', password='pass')
        self.superuser = User.objects.create_superuser(username='root', password='pass')

    def test_admin_alone_cannot_curate(self):
        bind_user_as_admin(self.user, self.catalog)
        self.assertFalse(user_can_curate(self.user, self.catalog))

    def test_curator_group_membership_grants_curation(self):
        curator_role = AccessRole.objects.get(name='Curator')
        group = get_or_create_curator_group(self.catalog)
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)
        self.assertTrue(user_can_curate(self.user, self.catalog))

    def test_curator_on_one_catalog_does_not_grant_another(self):
        curator_role = AccessRole.objects.get(name='Curator')
        group = get_or_create_curator_group(self.catalog)
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)
        self.assertFalse(user_can_curate(self.user, self.other_catalog))

    def test_entity_level_admin_does_not_grant_curation(self):
        item = make_catalog_item('m1', user=self.user)
        self.catalog.items.add(item)
        admin_role = AccessRole.objects.get(name='Admin')
        ct_entity = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct_entity, object_id=item.entity_id, role=admin_role,
        )
        self.assertFalse(user_can_curate(self.user, self.catalog))

    def test_superuser_bypasses_check(self):
        self.assertTrue(user_can_curate(self.superuser, self.catalog))

    def test_no_binding_at_all_returns_false(self):
        self.assertFalse(user_can_curate(self.user, self.catalog))


class GetOrCreateCuratorGroupTest(TestCase):

    def setUp(self):
        make_role('Curator', 4)
        self.catalog = make_catalog('Cat A')

    def test_creates_group_bound_to_catalog(self):
        group = get_or_create_curator_group(self.catalog)
        ct = ContentType.objects.get_for_model(Catalog)
        self.assertTrue(
            GroupResourceBinding.objects.filter(
                group=group, content_type=ct, object_id=self.catalog.pk
            ).exists()
        )

    def test_idempotent(self):
        group1 = get_or_create_curator_group(self.catalog)
        group2 = get_or_create_curator_group(self.catalog)
        self.assertEqual(group1.pk, group2.pk)


class CatalogCuratorAddViewTest(TestCase):

    def setUp(self):
        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='admin', password='pass')
        self.other = User.objects.create_user(username='other', password='pass', email='other@example.com')
        self.catalog = make_catalog('Cat A', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.url = reverse('catalog_curator_add', args=[self.catalog.pk])

    def test_requires_login(self):
        response = self.client.post(self.url, {'user_identifier': 'other'})
        self.assertEqual(response.status_code, 302)

    def test_non_admin_gets_403(self):
        self.client.force_login(self.other)
        response = self.client.post(self.url, {'user_identifier': 'other'})
        self.assertEqual(response.status_code, 403)

    def test_admin_can_grant_curator(self):
        self.client.force_login(self.admin_user)
        self.client.post(self.url, {'user_identifier': 'other'})
        group = get_or_create_curator_group(self.catalog)
        membership = GroupMembership.objects.filter(user=self.other, group=group).first()
        self.assertIsNotNone(membership)
        self.assertEqual(membership.role.name, 'Curator')

    def test_grant_by_email(self):
        self.client.force_login(self.admin_user)
        self.client.post(self.url, {'user_identifier': 'other@example.com'})
        group = get_or_create_curator_group(self.catalog)
        self.assertTrue(GroupMembership.objects.filter(user=self.other, group=group).exists())

    def test_unknown_user_returns_error(self):
        self.client.force_login(self.admin_user)
        response = self.client.post(self.url, {'user_identifier': 'nobody'})
        self.assertContains(response, 'No active user found')

    def test_duplicate_grant_returns_error(self):
        self.client.force_login(self.admin_user)
        self.client.post(self.url, {'user_identifier': 'other'})
        response = self.client.post(self.url, {'user_identifier': 'other'})
        self.assertContains(response, 'already a curator')


class CatalogCuratorRemoveViewTest(TestCase):

    def setUp(self):
        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='admin2', password='pass')
        self.curator_user = User.objects.create_user(username='curator', password='pass')
        self.catalog = make_catalog('Cat B', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        curator_role = AccessRole.objects.get(name='Curator')
        self.group = get_or_create_curator_group(self.catalog)
        GroupMembership.objects.create(user=self.curator_user, group=self.group, role=curator_role)
        self.url = reverse('catalog_curator_remove', args=[self.catalog.pk, self.curator_user.pk])

    def test_non_admin_gets_403(self):
        self.client.force_login(self.curator_user)
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 403)

    def test_admin_can_remove_curator(self):
        self.client.force_login(self.admin_user)
        self.client.post(self.url)
        self.assertFalse(
            GroupMembership.objects.filter(user=self.curator_user, group=self.group).exists()
        )
        # Revoked curator can no longer curate.
        self.assertFalse(user_can_curate(self.curator_user, self.catalog))


class CatalogItemCurateViewTest(TestCase):

    def setUp(self):
        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='admin3', password='pass')
        self.curator_user = User.objects.create_user(username='curator2', password='pass')
        self.catalog = make_catalog('Cat C', user=self.admin_user)
        self.other_catalog = make_catalog('Cat D', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        bind_user_as_admin(self.admin_user, self.other_catalog)

        curator_role = AccessRole.objects.get(name='Curator')
        group = get_or_create_curator_group(self.catalog)
        GroupMembership.objects.create(user=self.curator_user, group=group, role=curator_role)

        self.item = make_catalog_item('m1', user=self.admin_user)
        self.catalog.items.add(self.item)
        self.other_catalog.items.add(self.item)

        self.url = lambda catalog: reverse('catalog_item_curate', args=[catalog.pk, self.item.pk])

    def test_admin_alone_gets_403(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url(self.catalog))
        self.assertEqual(response.status_code, 403)

    def test_curator_can_get_page(self):
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url(self.catalog))
        self.assertEqual(response.status_code, 200)

    def test_curator_cannot_curate_unrelated_catalog(self):
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url(self.other_catalog))
        self.assertEqual(response.status_code, 403)

    def test_post_updates_status_for_this_catalog_only(self):
        self.client.force_login(self.curator_user)
        self.client.post(self.url(self.catalog), {'status': 'curated', 'note': 'looks good'})

        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item)
        self.assertEqual(curation_item.status, 'curated')
        self.assertEqual(curation_item.note, 'looks good')
        self.assertEqual(curation_item.curated_by, self.curator_user)
        self.assertIsNotNone(curation_item.curated_at)

        # The same item in the OTHER catalog is unaffected.
        other_curation_item = CatalogCurationItem.objects.get(catalog=self.other_catalog, item=self.item)
        self.assertEqual(other_curation_item.status, 'uncurated')

    def test_post_invalid_status_rejected(self):
        self.client.force_login(self.curator_user)
        response = self.client.post(self.url(self.catalog), {'status': 'bogus', 'note': ''})
        self.assertEqual(response.status_code, 200)
        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item)
        self.assertEqual(curation_item.status, 'uncurated')


class CatalogCurationViewTest(TestCase):

    def setUp(self):
        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='admin4', password='pass')
        self.curator_user = User.objects.create_user(username='curator3', password='pass')
        self.stranger = User.objects.create_user(username='stranger2', password='pass')
        self.catalog = make_catalog('Cat E', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)

        curator_role = AccessRole.objects.get(name='Curator')
        group = get_or_create_curator_group(self.catalog)
        GroupMembership.objects.create(user=self.curator_user, group=group, role=curator_role)

        self.item = make_catalog_item('m1', user=self.admin_user)
        self.catalog.items.add(self.item)
        self.url = reverse('catalog_curation', args=[self.catalog.pk])

    def test_stranger_gets_403(self):
        self.client.force_login(self.stranger)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_admin_sees_curator_management_section(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('curator_members', response.context)

    def test_curator_only_does_not_see_curator_management_section(self):
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('curator_members', response.context)

    def test_item_list_shows_pending_item(self):
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url)
        curation_items = list(response.context['curation_items'])
        self.assertEqual(len(curation_items), 1)
        self.assertEqual(curation_items[0].item.pk, self.item.pk)
