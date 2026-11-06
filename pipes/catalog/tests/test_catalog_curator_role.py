from importlib import import_module

import django.apps
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding,
)
from pipes.catalog.models import Catalog, CatalogCurationItem, CatalogGroup, CatalogItem
from pipes.catalog.helpers.utils import user_can_curate, user_can_curate_any_scope, user_can_curate_group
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


class UserCanCurateUngroupedTest(TestCase):

    def setUp(self):
        from pipes.catalog.models import CatalogUngroupedScope

        make_role('Curator', 4)
        make_role('Admin', 5)
        self.user = User.objects.create_user(username='ucurator', password='pass')
        self.catalog = make_catalog('Cat U')
        self.scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)

    def test_false_when_no_scope_row_exists(self):
        from pipes.catalog.models import CatalogUngroupedScope
        from pipes.catalog.helpers.utils import user_can_curate_ungrouped

        other_catalog = make_catalog('Cat U2')
        self.assertFalse(CatalogUngroupedScope.objects.filter(catalog=other_catalog).exists())
        self.assertFalse(user_can_curate_ungrouped(self.user, other_catalog))

    def test_true_for_curator_membership_bound_to_scope(self):
        from pipes.catalog.helpers.utils import user_can_curate_ungrouped

        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='Ungrouped Reviewers')
        ct = ContentType.objects.get_for_model(type(self.scope))
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=self.scope.pk)
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)
        self.assertTrue(user_can_curate_ungrouped(self.user, self.catalog))

    def test_admin_role_alone_does_not_satisfy(self):
        from pipes.catalog.helpers.utils import user_can_curate_ungrouped

        admin_role = AccessRole.objects.get(name='Admin')
        group = AccessGroup.objects.create(name='Ungrouped Admins')
        ct = ContentType.objects.get_for_model(type(self.scope))
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=self.scope.pk)
        GroupMembership.objects.create(user=self.user, group=group, role=admin_role)
        self.assertFalse(user_can_curate_ungrouped(self.user, self.catalog))

    def test_user_can_curate_any_scope_true_via_ungrouped(self):
        from pipes.catalog.helpers.utils import user_can_curate_any_scope

        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='Ungrouped Reviewers 2')
        ct = ContentType.objects.get_for_model(type(self.scope))
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=self.scope.pk)
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)
        self.assertTrue(user_can_curate_any_scope(self.user, self.catalog))


class UserCanCurateAnyScopeTest(TestCase):
    """user_can_curate_any_scope — true via catalog-wide, any CatalogGroup
    membership, or the catalog's CatalogUngroupedScope membership (ADR 0022)."""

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
                      'description': 'old desc', 'requirements': {}, 'other': {},
                      'authors': [{'first_name': 'A', 'last_name': 'Author', 'email': 'a@example.com',
                                   'organization': 'NLR'}]},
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
    no CatalogGroup within this catalog ("ungrouped") is curatable by a
    catalog-wide Curator, or by a Curator bound to that catalog's
    CatalogUngroupedScope row (see UserCanCurateUngroupedTest and the
    ungrouped-scope-curator tests below). Admin alone (no Curator grant
    anywhere) still gets 403."""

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

    def test_ungrouped_scope_curator_can_curate_ungrouped_item(self):
        from pipes.catalog.models import CatalogUngroupedScope

        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        ungrouped_curator = User.objects.create_user(username='ugcurator', password='pass')
        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='UG Reviewers')
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=scope.pk)
        GroupMembership.objects.create(user=ungrouped_curator, group=group, role=curator_role)

        self.client.force_login(ungrouped_curator)
        response = self.client.get(self.url(self.item_u))
        self.assertEqual(response.status_code, 200)

    def test_ungrouped_scope_curator_gets_403_on_grouped_item(self):
        from pipes.catalog.models import CatalogUngroupedScope

        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        ungrouped_curator = User.objects.create_user(username='ugcurator2', password='pass')
        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='UG Reviewers 2')
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=scope.pk)
        GroupMembership.objects.create(user=ungrouped_curator, group=group, role=curator_role)

        self.client.force_login(ungrouped_curator)
        response = self.client.get(self.url(self.item_a))
        self.assertEqual(response.status_code, 403)



# ---------------------------------------------------------------------------
# The classes below test CatalogCurationView, rewritten for ADR 0021: Curator
# is a plain role+binding check (no dedicated auto-named curator groups), and
# the page's collaborator/role management reuses collaborators_context() /
# partials/collaborators.html -- the exact same shape CatalogDetailView's
# per-group panels already use -- instead of a bespoke curator-scope modal.
# The former CatalogCuratorAddView/RemoveView, CatalogGroupCuratorAddView/
# RemoveView, and CatalogUngroupedCuratorAddView/RemoveView views (and their
# tests) are deleted outright -- there is no view left to test, since
# collaborator management now goes through the existing
# Catalog/CatalogGroup AccessGroup add/revoke/create/member views.
# ---------------------------------------------------------------------------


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
        group = AccessGroup.objects.create(name='Cat E Reviewers')
        bind_group_to_catalog(group, self.catalog)
        GroupMembership.objects.create(user=self.curator_user, group=group, role=curator_role)

        self.item = make_catalog_item('m1', user=self.admin_user)
        self.catalog.items.add(self.item)
        self.url = reverse('catalog_curation', args=[self.catalog.pk])

    def test_stranger_gets_403(self):
        self.client.force_login(self.stranger)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_admin_sees_catalog_wide_access_panel(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('access', response.context)
        self.assertIn('group_bindings', response.context['access'])
        self.assertIn('collab_create_url', response.context['access'])

    def test_curator_only_does_not_see_catalog_wide_access_panel(self):
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('access', response.context)

    def test_item_list_shows_pending_item(self):
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url)
        sections = response.context['sections']
        self.assertEqual(len(sections), 1)  # only the Ungrouped section (no CatalogGroups in this catalog)
        curation_items = sections[0]['curation_items']
        self.assertEqual(len(curation_items), 1)
        self.assertEqual(curation_items[0].item.pk, self.item.pk)

    def test_ungrouped_items_section_has_empty_access_panel_when_no_scope_row_exists(self):
        """The Ungrouped section always carries an access panel when visible to the
        viewer, even with no persisted CatalogUngroupedScope row yet — it just has
        no group bindings, which the template renders as the empty-state callout."""
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        section = next(s for s in response.context['sections'] if s['kind'] == 'ungrouped')
        self.assertIn('access', section)
        self.assertEqual(section['access']['group_bindings'], [])

    def test_admin_sees_all_sections_but_cannot_curate_without_grant(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        sections = response.context['sections']
        self.assertEqual(len(sections), 1)
        self.assertFalse(sections[0]['can_curate'])


class CatalogCurationViewNoEagerGroupCreationTest(TestCase):
    """Merely viewing the Curation page must never provision any AccessGroup
    or GroupResourceBinding for a section nobody has assigned a curator to
    yet. Under ADR 0021 there is no dedicated curator-group provisioning at
    all -- collaborator management goes through the ordinary Catalog/
    CatalogGroup AccessGroup views -- so this is now a plain no-side-effects
    check on the GET request."""

    def setUp(self):
        from pipes.catalog.models import CatalogGroup

        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='admin7', password='pass')
        self.catalog = make_catalog('Cat H', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.catalog_group = CatalogGroup.objects.create(catalog=self.catalog, name='Group X')
        self.url = reverse('catalog_curation', args=[self.catalog.pk])

    def test_viewing_page_as_admin_creates_no_access_groups(self):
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

    def test_sections_render_with_no_curators_and_empty_group_bindings(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        sections = {s['label']: s for s in response.context['sections']}
        self.assertEqual(sections['Group X']['access']['group_bindings'], [])

    def test_viewing_page_as_admin_creates_no_ungrouped_scope(self):
        from pipes.catalog.models import CatalogUngroupedScope

        before = CatalogUngroupedScope.objects.count()
        self.client.force_login(self.admin_user)
        self.client.get(self.url)
        self.assertEqual(CatalogUngroupedScope.objects.count(), before)


class CatalogGroupScopedCurationTest(TestCase):
    """Requirements 1/2/4: a group-scoped curator sees ONLY their assigned
    section(s), items are organized by section, and each group section's
    access panel matches CatalogDetailView's per-group panel shape
    (group_bindings/collab_create_url/etc.), with catalog-wide curators
    surfaced read-only via collaborators_context's catalog_wide_curators key."""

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

        group_a_group = AccessGroup.objects.create(name='Group A Reviewers')
        bind_group_to_catalog_group(group_a_group, self.group_a)
        GroupMembership.objects.create(user=self.group_a_curator, group=group_a_group, role=curator_role)

        catalog_wide_group = AccessGroup.objects.create(name='Cat F Reviewers')
        bind_group_to_catalog(catalog_wide_group, self.catalog)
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

    def test_admin_sees_every_section_each_with_own_access_panel(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        sections = {s['label']: s for s in response.context['sections']}
        self.assertEqual(set(sections), {'Group A', 'Group B', 'Ungrouped Items'})

        group_a_section = sections['Group A']
        self.assertIn('access', group_a_section)
        own_group_names = {gb.group.name for gb in group_a_section['access']['group_bindings']}
        self.assertIn('Group A Reviewers', own_group_names)
        catalog_wide_emails = {
            m.user.email for m in group_a_section['access']['catalog_wide_curators']
        }
        self.assertIn(self.catalog_wide_curator.email, catalog_wide_emails)

        group_b_section = sections['Group B']
        self.assertEqual(list(group_b_section['access']['group_bindings']), [])
        self.assertIn(
            self.catalog_wide_curator.email,
            {m.user.email for m in group_b_section['access']['catalog_wide_curators']},
        )

        # Ungrouped section always carries an access panel when visible, even with
        # no persisted CatalogUngroupedScope row yet — just with no group bindings.
        ungrouped_section = sections['Ungrouped Items']
        self.assertIn('access', ungrouped_section)
        self.assertEqual(ungrouped_section['access']['group_bindings'], [])

    def test_section_access_panel_matches_catalog_detail_views_shape(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        sections = {s['label']: s for s in response.context['sections']}
        access = sections['Group A']['access']
        for key in ('group_bindings', 'collab_create_url', 'collab_add_url', 'user_groups', 'roles', 'is_admin'):
            self.assertIn(key, access)

    def test_stranger_with_no_grant_gets_403(self):
        stranger = User.objects.create_user(username='stranger3', password='pass')
        self.client.force_login(stranger)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)


class PromoteUngroupedCuratorsMigrationTest(TestCase):
    """Migration 0006_promote_ungrouped_curators: a one-time data migration
    that promotes members of a legacy "Curators of {catalog} (Ungrouped)"
    AccessGroup to catalog-wide Curator status, then deletes the now-empty
    legacy group (ADR 0021 step 5 / Task 8). Calls the migration module's
    forward function directly against django.apps.apps, which is an
    acceptable stand-in for the historical apps registry here since this
    migration does no schema-shape operations."""

    def setUp(self):
        migration_module = import_module('pipes.catalog.migrations.0006_promote_ungrouped_curators')
        self.forward = migration_module.promote_ungrouped_curators_forward
        make_role('Curator', 4)
        make_role('Admin', 5)

    def _run_migration(self):
        self.forward(django.apps.apps, None)

    def test_migration_promotes_ungrouped_members_to_catalog_wide_and_deletes_legacy_group(self):
        catalog = make_catalog('Cat Ungrouped Promote')
        alice = User.objects.create_user(username='alice_ungrouped', password='pass')

        curator_role = AccessRole.objects.get(name='Curator')
        ungrouped_group = AccessGroup.objects.create(name=f'Curators of {catalog.name} (Ungrouped)')
        bind_group_to_catalog(ungrouped_group, catalog)
        GroupMembership.objects.create(user=alice, group=ungrouped_group, role=curator_role)

        self._run_migration()

        # The legacy "(Ungrouped)" group no longer exists.
        self.assertFalse(
            AccessGroup.objects.filter(name=f'Curators of {catalog.name} (Ungrouped)').exists()
        )

        # A catalog-wide group now exists with alice as Curator.
        catalog_wide_group = AccessGroup.objects.get(name=f'Curators of {catalog.name}')
        ct = ContentType.objects.get_for_model(Catalog)
        self.assertTrue(
            GroupResourceBinding.objects.filter(
                group=catalog_wide_group, content_type=ct, object_id=catalog.pk,
            ).exists()
        )
        membership = GroupMembership.objects.get(user=alice, group=catalog_wide_group)
        self.assertEqual(membership.role.name, 'Curator')

    def test_migration_does_not_duplicate_membership_for_already_catalog_wide_curator(self):
        catalog = make_catalog('Cat Bob Dup')
        bob = User.objects.create_user(username='bob_dup', password='pass')
        curator_role = AccessRole.objects.get(name='Curator')

        # Catalog-wide group already exists with bob as Curator.
        catalog_wide_group = AccessGroup.objects.create(name=f'Curators of {catalog.name}')
        bind_group_to_catalog(catalog_wide_group, catalog)
        GroupMembership.objects.create(user=bob, group=catalog_wide_group, role=curator_role)

        # The "(Ungrouped)" group ALSO has bob as a member.
        ungrouped_group = AccessGroup.objects.create(name=f'Curators of {catalog.name} (Ungrouped)')
        bind_group_to_catalog(ungrouped_group, catalog)
        GroupMembership.objects.create(user=bob, group=ungrouped_group, role=curator_role)

        # Should not raise IntegrityError.
        self._run_migration()

        self.assertEqual(
            GroupMembership.objects.filter(user=bob, group=catalog_wide_group).count(), 1
        )
        membership = GroupMembership.objects.get(user=bob, group=catalog_wide_group)
        self.assertEqual(membership.role.name, 'Curator')
        self.assertFalse(
            AccessGroup.objects.filter(name=f'Curators of {catalog.name} (Ungrouped)').exists()
        )

    def test_migration_leaves_unrelated_groups_untouched(self):
        catalog = make_catalog('Cat Unrelated')
        catalog_group = CatalogGroup.objects.create(catalog=catalog, name='Group A')
        curator_role = AccessRole.objects.get(name='Curator')
        carol = User.objects.create_user(username='carol_unrelated', password='pass')
        dave = User.objects.create_user(username='dave_unrelated', password='pass')

        # A per-CatalogGroup dedicated group — should be untouched.
        per_group_group = AccessGroup.objects.create(name=f'Curators of {catalog.name} / {catalog_group.name}')
        bind_group_to_catalog_group(per_group_group, catalog_group)
        GroupMembership.objects.create(user=carol, group=per_group_group, role=curator_role)

        # A plain unrelated collaborator group bound to the catalog — untouched.
        plain_group = AccessGroup.objects.create(name='Totally Unrelated Team')
        bind_group_to_catalog(plain_group, catalog)
        GroupMembership.objects.create(user=dave, group=plain_group, role=curator_role)

        self._run_migration()

        self.assertTrue(
            AccessGroup.objects.filter(pk=per_group_group.pk).exists()
        )
        self.assertTrue(
            GroupMembership.objects.filter(user=carol, group=per_group_group).exists()
        )
        self.assertTrue(
            AccessGroup.objects.filter(pk=plain_group.pk).exists()
        )
        self.assertTrue(
            GroupMembership.objects.filter(user=dave, group=plain_group).exists()
        )
        # No catalog-wide group was created since there was no "(Ungrouped)" group.
        self.assertFalse(
            AccessGroup.objects.filter(name=f'Curators of {catalog.name}').exists()
        )


class CatalogGroupScopedCurationNonAdminAccessTest(TestCase):
    """A scoped (non-admin) curator must see their section's access dict
    read-only (group name + roster), not just can_curate — the GET view
    must widen its access-building gate from is_admin-only to
    is_admin-or-can_curate."""

    def setUp(self):
        from pipes.catalog.models import CatalogGroup

        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='nadmin', password='pass')
        self.group_curator = User.objects.create_user(username='ncurator', password='pass')
        self.catalog = make_catalog('Cat N', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.catalog_group = CatalogGroup.objects.create(catalog=self.catalog, name='Group N')

        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='Group N Reviewers')
        bind_group_to_catalog_group(group, self.catalog_group)
        GroupMembership.objects.create(user=self.group_curator, group=group, role=curator_role)

        self.url = reverse('catalog_curation', args=[self.catalog.pk])

    def test_non_admin_curator_sees_own_section_access_readonly(self):
        self.client.force_login(self.group_curator)
        response = self.client.get(self.url)
        sections = {s['label']: s for s in response.context['sections']}
        self.assertIn('access', sections['Group N'])
        self.assertFalse(sections['Group N']['access']['is_admin'])
        self.assertEqual(len(sections['Group N']['access']['group_bindings']), 1)


class CatalogUngroupedScopeCurationViewTest(TestCase):

    def setUp(self):
        from pipes.catalog.models import CatalogUngroupedScope

        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='uvadmin', password='pass')
        self.catalog = make_catalog('Cat UV', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.url = reverse('catalog_curation', args=[self.catalog.pk])

    def test_access_key_present_but_empty_when_no_scope_row_exists(self):
        """A catalog whose Ungrouped scope has never been touched (no persisted
        CatalogUngroupedScope row) must still expose an `access` key for an
        admin, with no group bindings yet — this is the empty state the
        template renders as the "+ Access Group" callout, not an absent key."""
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        section = next(s for s in response.context['sections'] if s['kind'] == 'ungrouped')
        self.assertIn('access', section)
        self.assertEqual(section['access']['group_bindings'], [])
        self.assertTrue(section['access']['is_admin'])

    def test_access_key_present_once_scope_row_and_binding_exist(self):
        from pipes.catalog.models import CatalogUngroupedScope

        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='UV Reviewers')
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=scope.pk)
        GroupMembership.objects.create(user=self.admin_user, group=group, role=curator_role)

        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        section = next(s for s in response.context['sections'] if s['kind'] == 'ungrouped')
        self.assertIn('access', section)
        self.assertTrue(section['access']['is_admin'])
        self.assertEqual(len(section['access']['group_bindings']), 1)

    def test_non_admin_ungrouped_curator_sees_section_readonly(self):
        from pipes.catalog.models import CatalogUngroupedScope

        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        ungrouped_curator = User.objects.create_user(username='uvcurator', password='pass')
        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='UV Reviewers 2')
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=scope.pk)
        GroupMembership.objects.create(user=ungrouped_curator, group=group, role=curator_role)

        self.client.force_login(ungrouped_curator)
        response = self.client.get(self.url)
        section = next(s for s in response.context['sections'] if s['kind'] == 'ungrouped')
        self.assertTrue(section['can_curate'])
        self.assertIn('access', section)
        self.assertFalse(section['access']['is_admin'])

    def test_admin_sees_add_access_group_empty_state_when_no_scope_row_exists(self):
        """Regression test for the bug where a catalog whose Ungrouped scope has
        never been touched rendered NOTHING in the access area (not even the
        empty-state "+ Access Group" callout), permanently locking out the
        feature since the only views that create a CatalogUngroupedScope row
        are POST-only and unreachable without this callout's controls."""
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertIn('No access group attached', html)
        self.assertIn('Create &amp; Attach', html)


class CatalogCurationSectionTemplateTest(TestCase):

    def setUp(self):
        from pipes.catalog.models import CatalogGroup

        make_role('Curator', 4)
        make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='tadmin', password='pass')
        self.catalog = make_catalog('Cat T', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.catalog_group = CatalogGroup.objects.create(catalog=self.catalog, name='Group T')
        self.url = reverse('catalog_curation', args=[self.catalog.pk])

    def test_no_modal_markup_remains(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertNotIn('sectionAccessModal', html)
        self.assertNotIn('Manage Collaborators', html)

    def test_empty_group_section_shows_add_access_group_button(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        html = response.content.decode()
        # 'Access Group' alone is a false positive: the unrelated catalog left-sidebar
        # "Access Groups" settings nav link always contains that substring for any
        # authenticated user (see test_non_admin_curator_sees_no_mutating_controls's
        # own comment on the same issue). Assert the actual admin-only control copy.
        self.assertIn('Create &amp; Attach', html)

    def test_populated_group_section_shows_card_with_remove_button(self):
        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='Group T Reviewers')
        bind_group_to_catalog_group(group, self.catalog_group)
        GroupMembership.objects.create(user=self.admin_user, group=group, role=curator_role)
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertIn('Group T Reviewers', html)
        self.assertIn('Detach group', html)

    def test_non_admin_curator_sees_no_mutating_controls(self):
        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='Group T Reviewers 2')
        bind_group_to_catalog_group(group, self.catalog_group)
        member = User.objects.create_user(username='tmember', password='pass')
        GroupMembership.objects.create(user=member, group=group, role=curator_role)
        self.client.force_login(member)
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertIn('Group T Reviewers 2', html)
        self.assertNotIn('Detach group', html)
        # "Access Group" (the attach/create controls' section label) is admin-only —
        # note the unrelated left-sidebar "Access Groups" settings link is always
        # present for any authenticated user, so this asserts on the admin-gated
        # controls' own copy, not that bare substring.
        self.assertNotIn('Attach Existing', html)
        self.assertNotIn('Create &amp; Attach', html)
