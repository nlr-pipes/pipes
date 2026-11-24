from importlib import import_module

import django.apps
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding,
)
from pipes.catalog.models import Catalog, CatalogGroup
from pipes.catalog.helpers.utils import user_can_curate, user_can_curate_any_scope, user_can_curate_group
from pipes.catalog.tests import factories
from pipes.domain.models import Entity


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

    def test_user_can_curate_true_for_admin_role_same_group(self):
        # Admin of the catalog curates every item in it (ADR 0029 §7).
        group = AccessGroup.objects.create(name='Totally Normal Team Name')
        bind_group_to_catalog(group, self.catalog)
        admin_role = AccessRole.objects.get(name='Admin')
        GroupMembership.objects.create(user=self.user, group=group, role=admin_role)
        self.assertTrue(user_can_curate(self.user, self.catalog))

    def test_admin_binding_alone_can_curate(self):
        bind_user_as_admin(self.user, self.catalog)
        self.assertTrue(user_can_curate(self.user, self.catalog))

    def test_editor_role_cannot_curate(self):
        group = AccessGroup.objects.create(name='Editors')
        bind_group_to_catalog(group, self.catalog)
        editor_role, _ = AccessRole.objects.get_or_create(name='Editor', defaults={'level': 3})
        GroupMembership.objects.create(user=self.user, group=group, role=editor_role)
        self.assertFalse(user_can_curate(self.user, self.catalog))

    def test_curator_on_one_catalog_does_not_grant_another(self):
        group = AccessGroup.objects.create(name='Group For Cat A')
        bind_group_to_catalog(group, self.catalog)
        curator_role = AccessRole.objects.get(name='Curator')
        GroupMembership.objects.create(user=self.user, group=group, role=curator_role)
        self.assertFalse(user_can_curate(self.user, self.other_catalog))

    def test_entity_level_admin_does_not_grant_curation(self):
        item = factories.make_catalog_item(self.catalog, factories.make_master('m1'))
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

    def test_admin_of_ungrouped_scope_curates_it(self):
        from pipes.catalog.helpers.utils import user_can_curate_ungrouped

        admin_role = AccessRole.objects.get(name='Admin')
        group = AccessGroup.objects.create(name='Ungrouped Admins')
        ct = ContentType.objects.get_for_model(type(self.scope))
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=self.scope.pk)
        GroupMembership.objects.create(user=self.user, group=group, role=admin_role)
        self.assertTrue(user_can_curate_ungrouped(self.user, self.catalog))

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


