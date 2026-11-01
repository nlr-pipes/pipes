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
    return CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user)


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


class ScopedCuratorUtilsTest(TestCase):
    """New per-CatalogGroup and ungrouped curation scopes — exact-match,
    never falling back to catalog-wide status (callers compose that
    themselves, e.g. user_can_curate_any_scope)."""

    def setUp(self):
        from pipes.catalog.models import CatalogGroup
        make_role('Curator', 4)
        self.catalog = make_catalog('Cat Scope')
        self.other_catalog = make_catalog('Cat Scope Other')
        self.group_a = CatalogGroup.objects.create(catalog=self.catalog, name='Group A')
        self.group_b = CatalogGroup.objects.create(catalog=self.catalog, name='Group B')
        self.user = User.objects.create_user(username='scoped_u', password='pass')
        self.superuser = User.objects.create_superuser(username='scoped_root', password='pass')

    def test_get_or_create_group_curator_group_idempotent_and_bound(self):
        from pipes.catalog.models import CatalogGroup
        from pipes.catalog.utils import get_or_create_group_curator_group
        group1 = get_or_create_group_curator_group(self.group_a)
        group2 = get_or_create_group_curator_group(self.group_a)
        self.assertEqual(group1.pk, group2.pk)
        ct = ContentType.objects.get_for_model(CatalogGroup)
        self.assertTrue(
            GroupResourceBinding.objects.filter(
                group=group1, content_type=ct, object_id=self.group_a.pk
            ).exists()
        )

    def test_get_or_create_ungrouped_curator_group_idempotent_and_bound(self):
        from pipes.catalog.utils import get_or_create_ungrouped_curator_group
        group1 = get_or_create_ungrouped_curator_group(self.catalog)
        group2 = get_or_create_ungrouped_curator_group(self.catalog)
        self.assertEqual(group1.pk, group2.pk)
        ct = ContentType.objects.get_for_model(Catalog)
        self.assertTrue(
            GroupResourceBinding.objects.filter(
                group=group1, content_type=ct, object_id=self.catalog.pk
            ).exists()
        )

    def test_catalog_wide_and_ungrouped_groups_are_distinct(self):
        from pipes.catalog.utils import get_or_create_ungrouped_curator_group
        catalog_wide = get_or_create_curator_group(self.catalog)
        ungrouped = get_or_create_ungrouped_curator_group(self.catalog)
        self.assertNotEqual(catalog_wide.pk, ungrouped.pk)

    def test_user_can_curate_group_exact_match(self):
        from pipes.catalog.utils import get_or_create_group_curator_group, user_can_curate_group
        curator_role = AccessRole.objects.get(name='Curator')
        group = get_or_create_group_curator_group(self.group_a)
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)
        self.assertTrue(user_can_curate_group(self.user, self.group_a))
        self.assertFalse(user_can_curate_group(self.user, self.group_b))

    def test_group_curator_does_not_imply_catalog_wide(self):
        from pipes.catalog.utils import get_or_create_group_curator_group
        curator_role = AccessRole.objects.get(name='Curator')
        group = get_or_create_group_curator_group(self.group_a)
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)
        self.assertFalse(user_can_curate(self.user, self.catalog))

    def test_user_can_curate_ungrouped_exact_match(self):
        from pipes.catalog.utils import get_or_create_ungrouped_curator_group, user_can_curate_ungrouped
        curator_role = AccessRole.objects.get(name='Curator')
        group = get_or_create_ungrouped_curator_group(self.catalog)
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)
        self.assertTrue(user_can_curate_ungrouped(self.user, self.catalog))
        self.assertFalse(user_can_curate_ungrouped(self.user, self.other_catalog))

    def test_superuser_bypasses_group_and_ungrouped_checks(self):
        from pipes.catalog.utils import user_can_curate_group, user_can_curate_ungrouped
        self.assertTrue(user_can_curate_group(self.superuser, self.group_a))
        self.assertTrue(user_can_curate_ungrouped(self.superuser, self.catalog))

    def test_catalog_wide_curator_satisfies_any_scope(self):
        from pipes.catalog.utils import user_can_curate_any_scope
        curator_role = AccessRole.objects.get(name='Curator')
        group = get_or_create_curator_group(self.catalog)
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)
        self.assertTrue(user_can_curate_any_scope(self.user, self.catalog))

    def test_group_curator_satisfies_any_scope(self):
        from pipes.catalog.utils import get_or_create_group_curator_group, user_can_curate_any_scope
        curator_role = AccessRole.objects.get(name='Curator')
        group = get_or_create_group_curator_group(self.group_a)
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)
        self.assertTrue(user_can_curate_any_scope(self.user, self.catalog))

    def test_no_grant_anywhere_fails_any_scope(self):
        from pipes.catalog.utils import user_can_curate_any_scope
        self.assertFalse(user_can_curate_any_scope(self.user, self.catalog))


class CatalogGroupCuratorAddRemoveViewTest(TestCase):

    def setUp(self):
        from pipes.catalog.models import CatalogGroup
        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='group_admin', password='pass')
        self.other = User.objects.create_user(username='group_other', password='pass', email='group_other@example.com')
        self.catalog = make_catalog('Cat Group Admin', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.group = CatalogGroup.objects.create(catalog=self.catalog, name='Group X')
        self.add_url = reverse('catalog_group_curator_add', args=[self.catalog.pk, self.group.pk])

    def test_non_admin_gets_403(self):
        self.client.force_login(self.other)
        response = self.client.post(self.add_url, {'user_identifier': 'group_other'})
        self.assertEqual(response.status_code, 403)

    def test_admin_can_grant_and_revoke_group_curator(self):
        from pipes.catalog.utils import get_or_create_group_curator_group, user_can_curate_group
        self.client.force_login(self.admin_user)
        self.client.post(self.add_url, {'user_identifier': 'group_other'})
        group = get_or_create_group_curator_group(self.group)
        membership = GroupMembership.objects.filter(user=self.other, group=group).first()
        self.assertIsNotNone(membership)
        self.assertEqual(membership.role.name, 'Curator')
        self.assertTrue(user_can_curate_group(self.other, self.group))

        remove_url = reverse('catalog_group_curator_remove', args=[self.catalog.pk, self.group.pk, self.other.pk])
        self.client.post(remove_url)
        self.assertFalse(user_can_curate_group(self.other, self.group))


class CatalogUngroupedCuratorAddRemoveViewTest(TestCase):

    def setUp(self):
        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='ungrouped_admin', password='pass')
        self.other = User.objects.create_user(username='ungrouped_other', password='pass', email='ungrouped_other@example.com')
        self.catalog = make_catalog('Cat Ungrouped Admin', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.add_url = reverse('catalog_ungrouped_curator_add', args=[self.catalog.pk])

    def test_non_admin_gets_403(self):
        self.client.force_login(self.other)
        response = self.client.post(self.add_url, {'user_identifier': 'ungrouped_other'})
        self.assertEqual(response.status_code, 403)

    def test_admin_can_grant_and_revoke_ungrouped_curator(self):
        from pipes.catalog.utils import get_or_create_ungrouped_curator_group, user_can_curate_ungrouped
        self.client.force_login(self.admin_user)
        self.client.post(self.add_url, {'user_identifier': 'ungrouped_other'})
        group = get_or_create_ungrouped_curator_group(self.catalog)
        membership = GroupMembership.objects.filter(user=self.other, group=group).first()
        self.assertIsNotNone(membership)
        self.assertEqual(membership.role.name, 'Curator')
        self.assertTrue(user_can_curate_ungrouped(self.other, self.catalog))

        remove_url = reverse('catalog_ungrouped_curator_remove', args=[self.catalog.pk, self.other.pk])
        self.client.post(remove_url)
        self.assertFalse(user_can_curate_ungrouped(self.other, self.catalog))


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


class CatalogItemCurateViewMetadataTest(TestCase):
    """The curate page also renders and saves the item's schema-driven
    metadata (same form as CatalogItemEditView), so a Curator can correct
    descriptive fields in the same save as a status change, without needing
    separate Admin access to the metadata-only edit view."""

    def setUp(self):
        from pipes.family.models import Family

        make_role('Curator', 4)
        make_role('Admin', 5)
        Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'},
        )
        self.admin_user = User.objects.create_user(username='admin6', password='pass')
        self.curator_user = User.objects.create_user(username='curator3', password='pass')
        self.catalog = make_catalog('Cat G', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)

        curator_role = AccessRole.objects.get(name='Curator')
        group = get_or_create_curator_group(self.catalog)
        GroupMembership.objects.create(user=self.curator_user, group=group, role=curator_role)

        e = Entity.objects.create(family='default', kind='catalog_model', name='m2', created_by=self.admin_user)
        self.ev = EntityVersion.objects.create(
            entity=e, version=1, is_current=True,
            metadata={'name': 'm2', 'catalog_schema': 'default_catalog_model', 'type': 'Capacity Expansion',
                      'description': 'old desc', 'requirements': {}, 'other': {}},
        )
        self.item = CatalogItem.objects.create(entity=e, entity_version=self.ev, created_by=self.admin_user)
        self.catalog.items.add(self.item)

        self.url = reverse('catalog_item_curate', args=[self.catalog.pk, self.item.pk])

    def test_get_renders_editable_metadata_fields(self):
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertIn('name="description"', html)
        self.assertNotIn('disabled', html.split('Metadata</h6>')[1].split('Curation Status')[0])

    def test_post_saves_metadata_and_status_together(self):
        self.client.force_login(self.curator_user)
        ev_pk_before = self.ev.pk
        self.client.post(self.url, {
            'status': 'curated', 'note': 'reviewed',
            'name': 'm2', 'catalog_schema': 'default_catalog_model',
            'type': 'Capacity Expansion', 'description': 'new description',
        })

        self.ev.refresh_from_db()
        self.assertEqual(self.ev.pk, ev_pk_before)
        self.assertEqual(self.ev.metadata['description'], 'new description')

        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item)
        self.assertEqual(curation_item.status, 'curated')
        self.assertEqual(curation_item.note, 'reviewed')


class CatalogItemCurateViewScopedTest(TestCase):
    """A group-scoped curator can curate only items in their group; an
    ungrouped-scoped curator can curate only items with no CatalogGroup in
    this catalog. Neither can curate outside their assigned scope, and
    Admin alone (no Curator grant anywhere) still gets 403."""

    def setUp(self):
        from pipes.catalog.models import CatalogGroup
        from pipes.catalog.utils import get_or_create_group_curator_group, get_or_create_ungrouped_curator_group

        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='admin4', password='pass')
        self.group_a_curator = User.objects.create_user(username='curator_ga', password='pass')
        self.ungrouped_curator = User.objects.create_user(username='curator_ug', password='pass')
        self.catalog = make_catalog('Cat E', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)

        self.group_a = CatalogGroup.objects.create(catalog=self.catalog, name='Group A', order=1)
        self.group_b = CatalogGroup.objects.create(catalog=self.catalog, name='Group B', order=2)

        self.item_a = make_catalog_item('item-ga', user=self.admin_user)
        self.item_b = make_catalog_item('item-gb', user=self.admin_user)
        self.item_u = make_catalog_item('item-u2', user=self.admin_user)
        self.catalog.items.add(self.item_a, self.item_b, self.item_u)
        self.group_a.items.add(self.item_a)
        self.group_b.items.add(self.item_b)

        curator_role = AccessRole.objects.get(name='Curator')
        group_a_curator_group = get_or_create_group_curator_group(self.group_a)
        GroupMembership.objects.create(user=self.group_a_curator, group=group_a_curator_group, role=curator_role)

        ungrouped_curator_group = get_or_create_ungrouped_curator_group(self.catalog)
        GroupMembership.objects.create(user=self.ungrouped_curator, group=ungrouped_curator_group, role=curator_role)

        self.url = lambda item: reverse('catalog_item_curate', args=[self.catalog.pk, item.pk])

    def test_group_curator_can_curate_item_in_their_group(self):
        self.client.force_login(self.group_a_curator)
        response = self.client.get(self.url(self.item_a))
        self.assertEqual(response.status_code, 200)

        response = self.client.post(self.url(self.item_a), {'status': 'curated', 'note': ''})
        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item_a)
        self.assertEqual(curation_item.status, 'curated')

    def test_group_curator_gets_403_on_other_group(self):
        self.client.force_login(self.group_a_curator)
        response = self.client.get(self.url(self.item_b))
        self.assertEqual(response.status_code, 403)

    def test_group_curator_gets_403_on_ungrouped_item(self):
        self.client.force_login(self.group_a_curator)
        response = self.client.get(self.url(self.item_u))
        self.assertEqual(response.status_code, 403)

    def test_ungrouped_curator_can_curate_ungrouped_item(self):
        self.client.force_login(self.ungrouped_curator)
        response = self.client.get(self.url(self.item_u))
        self.assertEqual(response.status_code, 200)

        self.client.post(self.url(self.item_u), {'status': 'curated', 'note': ''})
        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item_u)
        self.assertEqual(curation_item.status, 'curated')

    def test_ungrouped_curator_gets_403_on_grouped_items(self):
        self.client.force_login(self.ungrouped_curator)
        self.assertEqual(self.client.get(self.url(self.item_a)).status_code, 403)
        self.assertEqual(self.client.get(self.url(self.item_b)).status_code, 403)

    def test_admin_alone_gets_403_on_every_scope(self):
        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(self.url(self.item_a)).status_code, 403)
        self.assertEqual(self.client.get(self.url(self.item_b)).status_code, 403)
        self.assertEqual(self.client.get(self.url(self.item_u)).status_code, 403)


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
        sections = response.context['sections']
        self.assertEqual(len(sections), 1)  # only the Ungrouped section (no CatalogGroups in this catalog)
        curation_items = sections[0]['curation_items']
        self.assertEqual(len(curation_items), 1)
        self.assertEqual(curation_items[0].item.pk, self.item.pk)

    def test_admin_sees_all_sections_but_cannot_curate_without_grant(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        sections = response.context['sections']
        self.assertEqual(len(sections), 1)
        self.assertFalse(sections[0]['can_curate'])


class CatalogCurationViewNoEagerGroupCreationTest(TestCase):
    """Merely viewing the Curation page must never provision a curator
    AccessGroup/GroupResourceBinding for a section nobody has assigned a
    curator to yet — only actually granting a curator (via the Add views)
    should create one. Regression test for groups being silently created
    just by an Admin opening the page."""

    def setUp(self):
        from pipes.catalog.models import CatalogGroup

        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='admin7', password='pass')
        self.catalog = make_catalog('Cat H', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.catalog_group = CatalogGroup.objects.create(catalog=self.catalog, name='Group X')
        self.url = reverse('catalog_curation', args=[self.catalog.pk])

    def test_viewing_page_as_admin_creates_no_curator_groups(self):
        from pipes.access.models import AccessGroup

        before = set(AccessGroup.objects.values_list('pk', flat=True))
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        after = set(AccessGroup.objects.values_list('pk', flat=True))
        self.assertEqual(before, after)

    def test_viewing_page_as_admin_creates_no_resource_bindings(self):
        from pipes.access.models import GroupResourceBinding

        before = GroupResourceBinding.objects.count()
        self.client.force_login(self.admin_user)
        self.client.get(self.url)
        self.assertEqual(GroupResourceBinding.objects.count(), before)

    def test_sections_render_with_no_curators_and_no_group_created(self):
        from pipes.access.models import AccessGroup

        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        sections = {s['label']: s for s in response.context['sections']}
        self.assertEqual(sections['Group X']['curator_members'], [])
        self.assertFalse(AccessGroup.objects.filter(name__startswith='Curators of').exists())


class CatalogGroupScopedCurationTest(TestCase):
    """Requirements 1/2/4: a group-scoped curator sees ONLY their assigned
    section(s), items are organized by section, and each section shows its
    curators (including catalog-wide ones, tagged as such)."""

    def setUp(self):
        from pipes.catalog.models import CatalogGroup
        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='admin5', password='pass')
        self.group_a_curator = User.objects.create_user(username='curator_a', password='pass')
        self.catalog_wide_curator = User.objects.create_user(username='curator_wide', password='pass')
        self.catalog = make_catalog('Cat F', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)

        self.group_a = CatalogGroup.objects.create(catalog=self.catalog, name='Group A', order=1)
        self.group_b = CatalogGroup.objects.create(catalog=self.catalog, name='Group B', order=2)

        self.item_a = make_catalog_item('item-a', user=self.admin_user)
        self.item_b = make_catalog_item('item-b', user=self.admin_user)
        self.ungrouped_item = make_catalog_item('item-u', user=self.admin_user)
        self.catalog.items.add(self.item_a, self.item_b, self.ungrouped_item)
        self.group_a.items.add(self.item_a)
        self.group_b.items.add(self.item_b)

        curator_role = AccessRole.objects.get(name='Curator')
        from pipes.catalog.utils import get_or_create_group_curator_group
        group_a_curator_group = get_or_create_group_curator_group(self.group_a)
        GroupMembership.objects.create(user=self.group_a_curator, group=group_a_curator_group, role=curator_role)

        catalog_wide_group = get_or_create_curator_group(self.catalog)
        GroupMembership.objects.create(user=self.catalog_wide_curator, group=catalog_wide_group, role=curator_role)

        self.url = reverse('catalog_curation', args=[self.catalog.pk])

    def test_group_scoped_curator_sees_only_their_section(self):
        self.client.force_login(self.group_a_curator)
        response = self.client.get(self.url)
        sections = response.context['sections']
        self.assertEqual(len(sections), 1)
        self.assertEqual(sections[0]['label'], 'Group A')
        self.assertTrue(sections[0]['can_curate'])

    def test_catalog_wide_curator_sees_every_section(self):
        self.client.force_login(self.catalog_wide_curator)
        response = self.client.get(self.url)
        sections = response.context['sections']
        labels = {s['label'] for s in sections}
        self.assertEqual(labels, {'Group A', 'Group B', 'Ungrouped Items'})
        self.assertTrue(all(s['can_curate'] for s in sections))

    def test_admin_sees_every_section_each_with_own_curator_list(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        sections = {s['label']: s for s in response.context['sections']}
        self.assertEqual(set(sections), {'Group A', 'Group B', 'Ungrouped Items'})

        group_a_section = sections['Group A']
        own_emails = {m.user.email for m in group_a_section['curator_members']}
        self.assertIn(self.group_a_curator.email, own_emails)
        catalog_wide_emails = {m.user.email for m in group_a_section['extra_curators']}
        self.assertIn(self.catalog_wide_curator.email, catalog_wide_emails)

        group_b_section = sections['Group B']
        self.assertEqual(list(group_b_section['curator_members']), [])
        self.assertIn(
            self.catalog_wide_curator.email,
            {m.user.email for m in group_b_section['extra_curators']},
        )

    def test_stranger_with_no_grant_gets_403(self):
        stranger = User.objects.create_user(username='stranger3', password='pass')
        self.client.force_login(stranger)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)
