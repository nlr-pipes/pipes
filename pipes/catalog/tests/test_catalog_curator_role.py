from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding,
)
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogItem
from pipes.catalog.utils import user_can_curate, user_can_curate_any_scope, user_can_curate_group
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


def bind_group_to_catalog(group, catalog):
    ct = ContentType.objects.get_for_model(Catalog)
    GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=catalog.pk)


def bind_group_to_catalog_group(group, catalog_group):
    ct = ContentType.objects.get_for_model(CatalogGroup)
    GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=catalog_group.pk)


def make_catalog_item(name, kind='catalog_model', user=None):
    e = Entity.objects.create(family='default', kind=kind, name=name, created_by=user)
    ev = EntityVersion.objects.create(entity=e, version=1, is_current=True, metadata={'name': name})
    return CatalogItem.objects.create(entity=e, entity_version=ev, created_by=user)


class UserCanCurateTest(TestCase):
    """Plain role+binding semantics (ADR 0021): no dedicated or
    auto-provisioned curator group, no group-name matching — any ordinary
    AccessGroup bound to the catalog with a Curator-role GroupMembership
    satisfies the check. Admin alone — even on the catalog itself — never
    satisfies curation permission. Replaces the old dedicated-group-based
    UserCanCurateTest/GetOrCreateCuratorGroupTest/ScopedCuratorUtilsTest."""

    def setUp(self):
        make_role('Curator', 4)
        make_role('Admin', 5)
        self.catalog = make_catalog('Cat A')
        self.other_catalog = make_catalog('Cat B')
        self.user = User.objects.create_user(username='u1', password='pass')
        self.superuser = User.objects.create_superuser(username='root', password='pass')

    def test_user_can_curate_true_for_curator_role_in_any_group_bound_to_catalog(self):
        # group is a perfectly ordinary AccessGroup — NOT named "Curators of ..." —
        # bound to the catalog, with this user's membership role = Curator
        group = AccessGroup.objects.create(name='Totally Normal Team Name')
        bind_group_to_catalog(group, self.catalog)
        curator_role = AccessRole.objects.get(name='Curator')
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)
        self.assertTrue(user_can_curate(self.user, self.catalog))

    def test_user_can_curate_false_for_admin_role_same_group(self):
        # Admin-role membership in a group bound to the catalog does NOT satisfy Curator
        group = AccessGroup.objects.create(name='Totally Normal Team Name')
        bind_group_to_catalog(group, self.catalog)
        admin_role = AccessRole.objects.get(name='Admin')
        GroupMembership.objects.create(user=self.user, group=group, role=admin_role)
        self.assertFalse(user_can_curate(self.user, self.catalog))

    def test_admin_binding_alone_cannot_curate(self):
        bind_user_as_admin(self.user, self.catalog)
        self.assertFalse(user_can_curate(self.user, self.catalog))

    def test_curator_on_one_catalog_does_not_grant_another(self):
        group = AccessGroup.objects.create(name='Group For Cat A')
        bind_group_to_catalog(group, self.catalog)
        curator_role = AccessRole.objects.get(name='Curator')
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

    def test_superuser_bypasses_all_checks(self):
        self.assertTrue(user_can_curate(self.superuser, self.catalog))
        catalog_group = CatalogGroup.objects.create(catalog=self.catalog, name='Group A')
        self.assertTrue(user_can_curate_group(self.superuser, catalog_group))
        self.assertTrue(user_can_curate_any_scope(self.superuser, self.catalog))

    def test_no_binding_at_all_returns_false(self):
        self.assertFalse(user_can_curate(self.user, self.catalog))


class UserCanCurateGroupTest(TestCase):
    """user_can_curate_group — same plain role+binding shape, scoped to a
    specific CatalogGroup's own GroupResourceBinding(s). Does not fall back to
    catalog-wide curator status."""

    def setUp(self):
        make_role('Curator', 4)
        make_role('Admin', 5)
        self.catalog = make_catalog('Cat Scope')
        self.group_a = CatalogGroup.objects.create(catalog=self.catalog, name='Group A')
        self.group_b = CatalogGroup.objects.create(catalog=self.catalog, name='Group B')
        self.user = User.objects.create_user(username='scoped_u', password='pass')

    def test_user_can_curate_group_scoped_to_one_catalog_group_only(self):
        group = AccessGroup.objects.create(name='Group A Reviewers')
        bind_group_to_catalog_group(group, self.group_a)
        curator_role = AccessRole.objects.get(name='Curator')
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)

        self.assertTrue(user_can_curate_group(self.user, self.group_a))
        self.assertFalse(user_can_curate_group(self.user, self.group_b))

    def test_group_curator_does_not_imply_catalog_wide(self):
        group = AccessGroup.objects.create(name='Group A Reviewers')
        bind_group_to_catalog_group(group, self.group_a)
        curator_role = AccessRole.objects.get(name='Curator')
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)

        self.assertFalse(user_can_curate(self.user, self.catalog))


class UserCanCurateAnyScopeTest(TestCase):
    """user_can_curate_any_scope — true via catalog-wide OR any CatalogGroup
    membership. The former dedicated 'ungrouped' scope no longer exists."""

    def setUp(self):
        make_role('Curator', 4)
        make_role('Admin', 5)
        self.catalog = make_catalog('Cat Any Scope')
        self.group_a = CatalogGroup.objects.create(catalog=self.catalog, name='Group A')
        self.user = User.objects.create_user(username='any_scope_u', password='pass')

    def test_user_can_curate_any_scope_true_via_catalog_group_membership(self):
        group = AccessGroup.objects.create(name='Group A Reviewers')
        bind_group_to_catalog_group(group, self.group_a)
        curator_role = AccessRole.objects.get(name='Curator')
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)

        self.assertTrue(user_can_curate_any_scope(self.user, self.catalog))

    def test_user_can_curate_any_scope_true_via_catalog_wide_membership(self):
        group = AccessGroup.objects.create(name='Catalog Reviewers')
        bind_group_to_catalog(group, self.catalog)
        curator_role = AccessRole.objects.get(name='Curator')
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)

        self.assertTrue(user_can_curate_any_scope(self.user, self.catalog))

    def test_no_grant_anywhere_fails_any_scope(self):
        self.assertFalse(user_can_curate_any_scope(self.user, self.catalog))


class CatalogItemCurateViewTest(TestCase):
    """CatalogItemCurateView access/behavior, rewritten to grant Curator via a
    plain AccessGroup + GroupResourceBinding instead of a dedicated
    auto-provisioned curator group."""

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
        group = AccessGroup.objects.create(name='Cat C Reviewers')
        bind_group_to_catalog(group, self.catalog)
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
        group = AccessGroup.objects.create(name='Cat G Reviewers')
        bind_group_to_catalog(group, self.catalog)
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
    """A group-scoped curator can curate only items in their group. An item in
    no CatalogGroup within this catalog ("ungrouped") is curatable only by a
    catalog-wide Curator — there is no separate ungrouped scope (ADR 0021
    step 5: the former user_can_curate_ungrouped branch is gone). Admin alone
    (no Curator grant anywhere) still gets 403."""

    def setUp(self):
        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='admin4', password='pass')
        self.group_a_curator = User.objects.create_user(username='curator_ga', password='pass')
        self.catalog_wide_curator = User.objects.create_user(username='curator_wide2', password='pass')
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

        group_a_group = AccessGroup.objects.create(name='Group A Reviewers')
        bind_group_to_catalog_group(group_a_group, self.group_a)
        GroupMembership.objects.create(user=self.group_a_curator, group=group_a_group, role=curator_role)

        catalog_wide_group = AccessGroup.objects.create(name='Cat E Reviewers')
        bind_group_to_catalog(catalog_wide_group, self.catalog)
        GroupMembership.objects.create(user=self.catalog_wide_curator, group=catalog_wide_group, role=curator_role)

        self.url = lambda item: reverse('catalog_item_curate', args=[self.catalog.pk, item.pk])

    def test_group_curator_can_curate_item_in_their_group(self):
        self.client.force_login(self.group_a_curator)
        response = self.client.get(self.url(self.item_a))
        self.assertEqual(response.status_code, 200)

        self.client.post(self.url(self.item_a), {'status': 'curated', 'note': ''})
        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item_a)
        self.assertEqual(curation_item.status, 'curated')

    def test_group_curator_gets_403_on_other_group(self):
        self.client.force_login(self.group_a_curator)
        response = self.client.get(self.url(self.item_b))
        self.assertEqual(response.status_code, 403)

    def test_group_curator_gets_403_on_ungrouped_item(self):
        # An ungrouped item is now curatable only by a catalog-wide Curator.
        self.client.force_login(self.group_a_curator)
        response = self.client.get(self.url(self.item_u))
        self.assertEqual(response.status_code, 403)

    def test_catalog_wide_curator_can_curate_ungrouped_item(self):
        self.client.force_login(self.catalog_wide_curator)
        response = self.client.get(self.url(self.item_u))
        self.assertEqual(response.status_code, 200)

        self.client.post(self.url(self.item_u), {'status': 'curated', 'note': ''})
        curation_item = CatalogCurationItem.objects.get(catalog=self.catalog, item=self.item_u)
        self.assertEqual(curation_item.status, 'curated')

    def test_catalog_wide_curator_can_curate_grouped_items_too(self):
        self.client.force_login(self.catalog_wide_curator)
        self.assertEqual(self.client.get(self.url(self.item_a)).status_code, 200)
        self.assertEqual(self.client.get(self.url(self.item_b)).status_code, 200)

    def test_admin_alone_gets_403_on_every_item(self):
        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(self.url(self.item_a)).status_code, 403)
        self.assertEqual(self.client.get(self.url(self.item_b)).status_code, 403)
        self.assertEqual(self.client.get(self.url(self.item_u)).status_code, 403)


# ---------------------------------------------------------------------------
# The classes below test VIEWS owned by Task 7 (CatalogCuratorAddView/
# RemoveView, CatalogGroupCuratorAddView/RemoveView,
# CatalogUngroupedCuratorAddView/RemoveView, CatalogCurationView, and the
# shared curator_scope_context()/partials/curator-scope.html convention).
# Per the Task 6 brief, they are deliberately left unmodified here — Task 7
# rewrites or deletes those view files and is expected to find and rewrite
# these test classes itself. They reference pipes.catalog.utils functions
# removed in this task (e.g. get_or_create_curator_group,
# get_or_create_group_curator_group, get_or_create_ungrouped_curator_group,
# user_can_curate_ungrouped) and the views themselves fail to import, so this
# whole module currently fails to load when Django resolves
# pipes/catalog/urls.py — this is the EXPECTED temporary breakage described
# in the Task 6 brief, not a defect in Task 6's own code.
# ---------------------------------------------------------------------------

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
        from pipes.catalog.utils import get_or_create_curator_group
        self.client.force_login(self.admin_user)
        self.client.post(self.url, {'user_identifier': 'other'})
        group = get_or_create_curator_group(self.catalog)
        membership = GroupMembership.objects.filter(user=self.other, group=group).first()
        self.assertIsNotNone(membership)
        self.assertEqual(membership.role.name, 'Curator')

    def test_grant_by_email(self):
        from pipes.catalog.utils import get_or_create_curator_group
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
        from pipes.catalog.utils import get_or_create_curator_group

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


class CatalogCurationViewTest(TestCase):

    def setUp(self):
        from pipes.catalog.utils import get_or_create_curator_group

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
        from pipes.catalog.utils import get_or_create_curator_group, get_or_create_group_curator_group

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
