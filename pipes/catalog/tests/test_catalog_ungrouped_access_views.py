from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogUngroupedScope


class CatalogUngroupedScopeModelTest(TestCase):
    def test_one_scope_per_catalog_and_str(self):
        catalog = Catalog.objects.create(name='Cat Z')
        scope = CatalogUngroupedScope.objects.create(catalog=catalog)
        self.assertEqual(str(scope), 'Cat Z / Ungrouped')
        self.assertEqual(catalog.ungrouped_scope, scope)

    def test_second_scope_for_same_catalog_rejected(self):
        catalog = Catalog.objects.create(name='Cat Y')
        CatalogUngroupedScope.objects.create(catalog=catalog)
        with self.assertRaises(Exception):
            CatalogUngroupedScope.objects.create(catalog=catalog)


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog(name, user=None):
    return Catalog.objects.create(name=name, created_by=user)


def bind_user_as_admin(user, catalog):
    admin_role = make_role('Admin', 5)
    ct = ContentType.objects.get_for_model(Catalog)
    UserResourceBinding.objects.get_or_create(
        user=user, content_type=ct, object_id=catalog.pk,
        defaults={'role': admin_role},
    )


class CatalogUngroupedAccessGroupAddViewTest(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user(username='uadmin', email='uadmin@example.com', password='pass')
        self.other = User.objects.create_user(username='uother', email='uother@example.com', password='pass')
        self.catalog = make_catalog('Cat', user=self.admin)
        bind_user_as_admin(self.admin, self.catalog)
        self.group = AccessGroup.objects.create(name='MyGroup')
        GroupMembership.objects.create(user=self.admin, group=self.group, role=make_role('Admin', 5))
        self.url = reverse('catalog_ungrouped_access_group_add', args=[self.catalog.pk])

    def test_non_admin_gets_403(self):
        self.client.force_login(self.other)
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 403)

    def test_admin_attach_creates_scope_row_and_binding(self):
        self.assertFalse(CatalogUngroupedScope.objects.filter(catalog=self.catalog).exists())
        self.client.force_login(self.admin)
        response = self.client.post(self.url, {'group_id': self.group.pk})
        self.assertEqual(response.status_code, 200)
        scope = CatalogUngroupedScope.objects.get(catalog=self.catalog)
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        self.assertTrue(
            GroupResourceBinding.objects.filter(group=self.group, content_type=ct, object_id=scope.pk).exists()
        )

    def test_attach_group_you_do_not_belong_to_is_rejected(self):
        unrelated_group = AccessGroup.objects.create(name='Unrelated')
        self.client.force_login(self.admin)
        response = self.client.post(self.url, {'group_id': unrelated_group.pk})
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        scope = CatalogUngroupedScope.objects.filter(catalog=self.catalog).first()
        if scope is not None:
            self.assertFalse(
                GroupResourceBinding.objects.filter(group=unrelated_group, content_type=ct, object_id=scope.pk).exists()
            )


class CatalogUngroupedAccessGroupRevokeViewTest(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user(username='uadmin2', email='uadmin2@example.com', password='pass')
        self.catalog = make_catalog('Cat2', user=self.admin)
        bind_user_as_admin(self.admin, self.catalog)
        self.scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        self.group = AccessGroup.objects.create(name='RevokeGroup')
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=self.group, content_type=ct, object_id=self.scope.pk)
        self.url = reverse('catalog_ungrouped_access_group_revoke', args=[self.catalog.pk, self.group.pk])

    def test_admin_can_revoke(self):
        self.client.force_login(self.admin)
        self.client.post(self.url)
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        self.assertFalse(
            GroupResourceBinding.objects.filter(group=self.group, content_type=ct, object_id=self.scope.pk).exists()
        )

    def test_revoke_blocked_when_group_is_catalogs_only_admin_binding(self):
        """Mirrors CatalogAccessGroupRevokeView's existing last_admin_check guard
        (pipes/catalog/views/CatalogAccessGroupRevokeView.py) — a CatalogUngroupedScope
        has no own-admin concept, but the group it's attached to may ALSO be bound
        directly to the Catalog as that catalog's only Admin-holding group; revoking
        it from the Catalog itself must stay blocked. This test targets the
        *catalog-level* revoke view (already existing), not the new ungrouped one,
        to prove the new scope doesn't bypass that unrelated guard — the ungrouped
        revoke view itself has no own-admin concept to protect, so it never calls
        last_admin_check at all (same as CatalogGroupAccessGroupRevokeView today)."""
        admin_role = make_role('Admin', 5)
        ct_catalog = ContentType.objects.get_for_model(Catalog)
        GroupResourceBinding.objects.create(group=self.group, content_type=ct_catalog, object_id=self.catalog.pk)
        GroupMembership.objects.create(user=self.admin, group=self.group, role=admin_role)
        UserResourceBinding.objects.filter(user=self.admin, content_type=ct_catalog, object_id=self.catalog.pk).delete()

        catalog_revoke_url = reverse('catalog_access_group_revoke', args=[self.catalog.pk, self.group.pk])
        self.client.force_login(self.admin)
        response = self.client.post(catalog_revoke_url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            GroupResourceBinding.objects.filter(group=self.group, content_type=ct_catalog, object_id=self.catalog.pk).exists()
        )

    def test_revoke_from_ungrouped_scope_itself_has_no_admin_concept_to_block(self):
        """The CatalogUngroupedScope binding itself is never last-admin-checked
        (same as CatalogGroupAccessGroupRevokeView — see pipes/catalog/views/
        CatalogGroupAccessGroupRevokeView.py, which calls no last_admin_check at
        all) — removing this binding always succeeds regardless of the group's
        role here, since a CatalogUngroupedScope has no own-admin coverage to
        protect."""
        self.client.force_login(self.admin)
        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 200)
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        self.assertFalse(
            GroupResourceBinding.objects.filter(group=self.group, content_type=ct, object_id=self.scope.pk).exists()
        )


class CatalogUngroupedCollaboratorCreateViewTest(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user(username='uadmin3', email='uadmin3@example.com', password='pass')
        self.catalog = make_catalog('Cat3', user=self.admin)
        bind_user_as_admin(self.admin, self.catalog)
        self.url = reverse('catalog_ungrouped_access_group_create', args=[self.catalog.pk])

    def test_admin_create_and_attach_new_group(self):
        self.client.force_login(self.admin)
        self.client.post(self.url, {'name': 'New UG Group'})
        group = AccessGroup.objects.get(name='New UG Group')
        scope = CatalogUngroupedScope.objects.get(catalog=self.catalog)
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        self.assertTrue(
            GroupResourceBinding.objects.filter(group=group, content_type=ct, object_id=scope.pk).exists()
        )


class CatalogUngroupedCollaboratorMemberViewTest(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user(username='uadmin4', email='uadmin4@example.com', password='pass')
        self.member = User.objects.create_user(username='umember', email='umember@example.com', password='pass')
        self.catalog = make_catalog('Cat4', user=self.admin)
        bind_user_as_admin(self.admin, self.catalog)
        self.scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        self.group = AccessGroup.objects.create(name='MemberGroup')
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=self.group, content_type=ct, object_id=self.scope.pk)
        self.contributor_role = make_role('Contributor', 2)
        self.add_url = reverse('catalog_ungrouped_access_group_member_add', args=[self.catalog.pk, self.group.pk])

    def test_admin_can_add_member_without_being_group_member(self):
        self.assertFalse(GroupMembership.objects.filter(group=self.group, user=self.admin).exists())
        self.client.force_login(self.admin)
        self.client.post(self.add_url, {'email': self.member.email, 'role_id': self.contributor_role.pk})
        self.assertTrue(
            GroupMembership.objects.filter(group=self.group, user=self.member, role=self.contributor_role).exists()
        )
