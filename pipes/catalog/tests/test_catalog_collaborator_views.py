from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding,
)
from pipes.catalog.models import Catalog, CatalogGroup


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_catalog(name, user=None):
    return Catalog.objects.create(name=name, created_by=user)


def make_catalog_group(catalog, name):
    return CatalogGroup.objects.create(catalog=catalog, name=name)


def bind_user_as_admin(user, catalog):
    admin_role = make_role('Admin', 5)
    ct = ContentType.objects.get_for_model(Catalog)
    UserResourceBinding.objects.get_or_create(
        user=user, content_type=ct, object_id=catalog.pk,
        defaults={'role': admin_role},
    )


class CatalogCollaboratorCreateViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='admin', password='pass')
        self.other = User.objects.create_user(username='other', password='pass')
        self.catalog = make_catalog('Cat', user=self.user)
        bind_user_as_admin(self.user, self.catalog)
        self.url = reverse('catalog_access_group_create', args=[self.catalog.pk])

    def test_requires_login(self):
        response = self.client.post(self.url, {'name': 'NLR Team'})
        self.assertEqual(response.status_code, 302)

    def test_non_admin_gets_403(self):
        self.client.force_login(self.other)
        response = self.client.post(self.url, {'name': 'NLR Team'})
        self.assertEqual(response.status_code, 403)

    def test_admin_can_create_and_attach_new_group(self):
        self.client.force_login(self.user)
        self.client.post(self.url, {'name': 'NLR Team', 'description': 'desc'})
        group = AccessGroup.objects.get(name='NLR Team')
        ct = ContentType.objects.get_for_model(Catalog)
        self.assertTrue(
            GroupResourceBinding.objects.filter(
                group=group, content_type=ct, object_id=self.catalog.pk
            ).exists()
        )
        self.assertTrue(
            GroupMembership.objects.filter(
                group=group, user=self.user, role=self.admin_role
            ).exists()
        )

    def test_missing_name_returns_error(self):
        self.client.force_login(self.user)
        count_before = AccessGroup.objects.count()
        response = self.client.post(self.url, {'description': 'desc'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(AccessGroup.objects.count(), count_before)


class CatalogCollaboratorMemberViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.contributor_role = make_role('Contributor', 2)
        self.viewer_role = make_role('Viewer', 1)
        self.catalog_admin = User.objects.create_user(username='catadmin', password='pass')
        self.other = User.objects.create_user(username='other', password='pass')
        self.member_user = User.objects.create_user(username='member', password='pass')
        self.catalog = make_catalog('Cat', user=self.catalog_admin)
        bind_user_as_admin(self.catalog_admin, self.catalog)

        self.group = AccessGroup.objects.create(name='TeamA')
        ct = ContentType.objects.get_for_model(Catalog)
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.catalog.pk
        )

        self.add_url = reverse(
            'catalog_access_group_member_add', args=[self.catalog.pk, self.group.pk]
        )

    def _remove_url(self, uid):
        return reverse(
            'catalog_access_group_member_remove', args=[self.catalog.pk, self.group.pk, uid]
        )

    def _role_url(self, uid):
        return reverse(
            'catalog_access_group_member_role_update', args=[self.catalog.pk, self.group.pk, uid]
        )

    def test_add_member_requires_catalog_admin_not_group_admin(self):
        # catalog_admin is Catalog Admin but NOT a member of self.group at all —
        # the add must still succeed, proving the gate is resource-admin, not
        # group-internal-admin.
        self.assertFalse(
            GroupMembership.objects.filter(group=self.group, user=self.catalog_admin).exists()
        )
        self.client.force_login(self.catalog_admin)
        response = self.client.post(
            self.add_url, {'user_id': self.member_user.pk, 'role_id': self.contributor_role.pk}
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group, user=self.member_user, role=self.contributor_role
            ).exists()
        )

    def test_add_member_success(self):
        self.client.force_login(self.catalog_admin)
        self.client.post(
            self.add_url, {'user_id': self.member_user.pk, 'role_id': self.viewer_role.pk}
        )
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group, user=self.member_user, role=self.viewer_role
            ).exists()
        )

    def test_remove_member_success(self):
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.viewer_role
        )
        self.client.force_login(self.catalog_admin)
        response = self.client.post(self._remove_url(self.member_user.pk))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            GroupMembership.objects.filter(group=self.group, user=self.member_user).exists()
        )

    def test_remove_member_blocked_when_it_would_leave_catalog_without_admin(self):
        # Make self.group the catalog's ONLY Admin coverage by giving member_user
        # the Admin role in it and removing the catalog_admin's own UserResourceBinding
        # admin coverage. The acting user is a superuser (bypasses the resource-admin
        # gate) so the test isolates the "last admin" guard rather than the 403 gate.
        UserResourceBinding.objects.filter(
            content_type=ContentType.objects.get_for_model(Catalog), object_id=self.catalog.pk
        ).delete()
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.admin_role
        )
        superuser = User.objects.create_superuser(username='root', password='pass')
        self.client.force_login(superuser)
        response = self.client.post(self._remove_url(self.member_user.pk))
        self.assertContains(response, 'would be left with no Admin')
        self.assertTrue(
            GroupMembership.objects.filter(group=self.group, user=self.member_user).exists()
        )

    def test_update_role_success(self):
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.viewer_role
        )
        self.client.force_login(self.catalog_admin)
        response = self.client.post(
            self._role_url(self.member_user.pk), {'role_id': self.contributor_role.pk}
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group, user=self.member_user, role=self.contributor_role
            ).exists()
        )

    def test_update_role_blocked_same_as_remove(self):
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.admin_role
        )
        UserResourceBinding.objects.filter(
            content_type=ContentType.objects.get_for_model(Catalog), object_id=self.catalog.pk
        ).delete()
        superuser = User.objects.create_superuser(username='root2', password='pass')
        self.client.force_login(superuser)
        response = self.client.post(
            self._role_url(self.member_user.pk), {'role_id': self.viewer_role.pk}
        )
        self.assertContains(response, 'would be left with no Admin')
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group, user=self.member_user, role=self.admin_role
            ).exists()
        )

    def test_non_catalog_admin_gets_403_for_all_three_actions(self):
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.viewer_role
        )
        self.client.force_login(self.other)

        response = self.client.post(
            self.add_url, {'user_id': self.other.pk, 'role_id': self.viewer_role.pk}
        )
        self.assertEqual(response.status_code, 403)

        response = self.client.post(self._remove_url(self.member_user.pk))
        self.assertEqual(response.status_code, 403)

        response = self.client.post(
            self._role_url(self.member_user.pk), {'role_id': self.contributor_role.pk}
        )
        self.assertEqual(response.status_code, 403)

    def test_remove_member_blocked_when_last_admin_is_via_group_membership(self):
        # Gap-closing coverage: user_has_role_on_object grants Admin via group
        # membership, not just direct UserResourceBinding or superuser. Make
        # member_user an Admin *member of self.group* (which is bound to the
        # catalog) — this is now their ONLY source of catalog-admin access, and
        # the ONLY Admin coverage on the catalog at all. Have member_user log in
        # and attempt to remove themselves. This proves (a) the 403 gate passes
        # via group-conferred Admin (not direct binding or superuser), and
        # (b) the last-admin guard still blocks the self-demotion in that case.
        UserResourceBinding.objects.filter(
            content_type=ContentType.objects.get_for_model(Catalog), object_id=self.catalog.pk
        ).delete()
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.admin_role
        )
        self.client.force_login(self.member_user)
        response = self.client.post(self._remove_url(self.member_user.pk))
        self.assertContains(response, 'would be left with no Admin')
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group, user=self.member_user, role=self.admin_role
            ).exists()
        )


class CatalogCollaboratorMemberViewCrossResourceTest(TestCase):
    """Regression coverage for the cross-resource IDOR: being Admin of catalog A must
    never let you touch membership of a group that is bound only to catalog B (or to
    any other resource), even though the URL's `pk` is catalog A's own id.
    """

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.catalog_a_admin = User.objects.create_user(username='catAadmin', password='pass')
        self.victim_user = User.objects.create_user(username='victim', password='pass')

        self.catalog_a = make_catalog('Catalog A', user=self.catalog_a_admin)
        bind_user_as_admin(self.catalog_a_admin, self.catalog_a)

        self.catalog_b = make_catalog('Catalog B')
        self.group_b_only = AccessGroup.objects.create(name='TeamB-only')
        ct = ContentType.objects.get_for_model(Catalog)
        GroupResourceBinding.objects.create(
            group=self.group_b_only, content_type=ct, object_id=self.catalog_b.pk
        )
        GroupMembership.objects.create(
            group=self.group_b_only, user=self.victim_user, role=self.viewer_role
        )

        # Attacker (catalog_a_admin) targets catalog A's own URL (their own pk) but
        # supplies catalog B's group id — group_b_only has no binding to catalog_a.
        self.add_url = reverse(
            'catalog_access_group_member_add', args=[self.catalog_a.pk, self.group_b_only.pk]
        )
        self.remove_url = reverse(
            'catalog_access_group_member_remove',
            args=[self.catalog_a.pk, self.group_b_only.pk, self.victim_user.pk],
        )
        self.role_url = reverse(
            'catalog_access_group_member_role_update',
            args=[self.catalog_a.pk, self.group_b_only.pk, self.victim_user.pk],
        )

    def test_add_member_on_unbound_group_is_rejected(self):
        self.client.force_login(self.catalog_a_admin)
        response = self.client.post(
            self.add_url,
            {'user_id': self.catalog_a_admin.pk, 'role_id': self.admin_role.pk},
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            GroupMembership.objects.filter(
                group=self.group_b_only, user=self.catalog_a_admin
            ).exists()
        )

    def test_remove_member_on_unbound_group_is_rejected(self):
        self.client.force_login(self.catalog_a_admin)
        response = self.client.post(self.remove_url)
        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group_b_only, user=self.victim_user, role=self.viewer_role
            ).exists()
        )

    def test_update_role_on_unbound_group_is_rejected(self):
        self.client.force_login(self.catalog_a_admin)
        response = self.client.post(self.role_url, {'role_id': self.admin_role.pk})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group_b_only, user=self.victim_user, role=self.viewer_role
            ).exists()
        )


class CatalogGroupCollaboratorCreateViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='admin', password='pass')
        self.other = User.objects.create_user(username='other', password='pass')
        self.catalog = make_catalog('Cat', user=self.user)
        self.catalog_group = make_catalog_group(self.catalog, 'Group A')
        bind_user_as_admin(self.user, self.catalog)
        self.url = reverse(
            'catalog_group_access_group_create', args=[self.catalog.pk, self.catalog_group.pk]
        )

    def test_requires_login(self):
        response = self.client.post(self.url, {'name': 'NLR Team'})
        self.assertEqual(response.status_code, 302)

    def test_non_admin_gets_403(self):
        self.client.force_login(self.other)
        response = self.client.post(self.url, {'name': 'NLR Team'})
        self.assertEqual(response.status_code, 403)

    def test_admin_on_parent_catalog_but_not_on_group_can_create(self):
        # There is no "admin on a CatalogGroup" concept to test against — this confirms
        # the existing parent-catalog-admin gating pattern (same as
        # CatalogGroupAccessGroupAddView/RevokeView) still applies unchanged here.
        self.client.force_login(self.user)
        response = self.client.post(self.url, {'name': 'NLR Team', 'description': 'desc'})
        self.assertEqual(response.status_code, 200)
        group = AccessGroup.objects.get(name='NLR Team')
        ct = ContentType.objects.get_for_model(CatalogGroup)
        self.assertTrue(
            GroupResourceBinding.objects.filter(
                group=group, content_type=ct, object_id=self.catalog_group.pk
            ).exists()
        )
        self.assertTrue(
            GroupMembership.objects.filter(
                group=group, user=self.user, role=self.admin_role
            ).exists()
        )

    def test_missing_name_returns_error(self):
        self.client.force_login(self.user)
        count_before = AccessGroup.objects.count()
        response = self.client.post(self.url, {'description': 'desc'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(AccessGroup.objects.count(), count_before)


class CatalogGroupCollaboratorMemberViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.contributor_role = make_role('Contributor', 2)
        self.viewer_role = make_role('Viewer', 1)
        self.catalog_admin = User.objects.create_user(username='catadmin', password='pass')
        self.other = User.objects.create_user(username='other', password='pass')
        self.member_user = User.objects.create_user(username='member', password='pass')
        self.catalog = make_catalog('Cat', user=self.catalog_admin)
        self.catalog_group = make_catalog_group(self.catalog, 'Group A')
        bind_user_as_admin(self.catalog_admin, self.catalog)

        self.group = AccessGroup.objects.create(name='TeamA')
        ct = ContentType.objects.get_for_model(CatalogGroup)
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ct, object_id=self.catalog_group.pk
        )

        self.add_url = reverse(
            'catalog_group_access_group_member_add',
            args=[self.catalog.pk, self.catalog_group.pk, self.group.pk],
        )

    def _remove_url(self, uid):
        return reverse(
            'catalog_group_access_group_member_remove',
            args=[self.catalog.pk, self.catalog_group.pk, self.group.pk, uid],
        )

    def _role_url(self, uid):
        return reverse(
            'catalog_group_access_group_member_role_update',
            args=[self.catalog.pk, self.catalog_group.pk, self.group.pk, uid],
        )

    def _grant_baseline_admin(self):
        # Unlike Catalog (which gets implicit Admin coverage via a UserResourceBinding
        # from bind_user_as_admin), a CatalogGroup has no such baseline — its only Admin
        # coverage is whatever GroupMembership(s) are bound to it. Tests that exercise
        # the ordinary (non-last-admin) success path need some OTHER Admin coverage on
        # catalog_group so that acting on member_user's own (non-Admin) membership isn't
        # itself misread as "would leave catalog_group with no Admin."
        baseline_admin = User.objects.create_user(username='baseline_admin', password='pass')
        baseline_group = AccessGroup.objects.create(name='Baseline')
        ct = ContentType.objects.get_for_model(CatalogGroup)
        GroupResourceBinding.objects.create(
            group=baseline_group, content_type=ct, object_id=self.catalog_group.pk
        )
        GroupMembership.objects.create(group=baseline_group, user=baseline_admin, role=self.admin_role)

    def test_add_member_requires_catalog_admin_not_group_admin(self):
        # catalog_admin is Admin of the parent Catalog but NOT a member of self.group at
        # all — the add must still succeed, proving the gate is parent-catalog-resource-
        # admin, not group-internal-admin.
        self.assertFalse(
            GroupMembership.objects.filter(group=self.group, user=self.catalog_admin).exists()
        )
        self.client.force_login(self.catalog_admin)
        response = self.client.post(
            self.add_url, {'user_id': self.member_user.pk, 'role_id': self.contributor_role.pk}
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group, user=self.member_user, role=self.contributor_role
            ).exists()
        )

    def test_add_member_success(self):
        self.client.force_login(self.catalog_admin)
        self.client.post(
            self.add_url, {'user_id': self.member_user.pk, 'role_id': self.viewer_role.pk}
        )
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group, user=self.member_user, role=self.viewer_role
            ).exists()
        )

    def test_remove_member_success(self):
        self._grant_baseline_admin()
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.viewer_role
        )
        self.client.force_login(self.catalog_admin)
        response = self.client.post(self._remove_url(self.member_user.pk))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            GroupMembership.objects.filter(group=self.group, user=self.member_user).exists()
        )

    def test_remove_member_blocked_when_it_would_leave_catalog_group_without_admin(self):
        # Make self.group the CatalogGroup's ONLY Admin coverage by giving member_user
        # the Admin role in it and removing the catalog_admin's own UserResourceBinding
        # admin coverage on the parent catalog. The acting user is a superuser (bypasses
        # the resource-admin gate) so the test isolates the "last admin" guard rather
        # than the 403 gate.
        UserResourceBinding.objects.filter(
            content_type=ContentType.objects.get_for_model(Catalog), object_id=self.catalog.pk
        ).delete()
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.admin_role
        )
        superuser = User.objects.create_superuser(username='root', password='pass')
        self.client.force_login(superuser)
        response = self.client.post(self._remove_url(self.member_user.pk))
        self.assertContains(response, 'would be left with no Admin')
        self.assertTrue(
            GroupMembership.objects.filter(group=self.group, user=self.member_user).exists()
        )

    def test_update_role_success(self):
        self._grant_baseline_admin()
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.viewer_role
        )
        self.client.force_login(self.catalog_admin)
        response = self.client.post(
            self._role_url(self.member_user.pk), {'role_id': self.contributor_role.pk}
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group, user=self.member_user, role=self.contributor_role
            ).exists()
        )

    def test_update_role_blocked_same_as_remove(self):
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.admin_role
        )
        UserResourceBinding.objects.filter(
            content_type=ContentType.objects.get_for_model(Catalog), object_id=self.catalog.pk
        ).delete()
        superuser = User.objects.create_superuser(username='root2', password='pass')
        self.client.force_login(superuser)
        response = self.client.post(
            self._role_url(self.member_user.pk), {'role_id': self.viewer_role.pk}
        )
        self.assertContains(response, 'would be left with no Admin')
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group, user=self.member_user, role=self.admin_role
            ).exists()
        )

    def test_non_catalog_admin_gets_403_for_all_three_actions(self):
        self._grant_baseline_admin()
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.viewer_role
        )
        self.client.force_login(self.other)

        response = self.client.post(
            self.add_url, {'user_id': self.other.pk, 'role_id': self.viewer_role.pk}
        )
        self.assertEqual(response.status_code, 403)

        response = self.client.post(self._remove_url(self.member_user.pk))
        self.assertEqual(response.status_code, 403)

        response = self.client.post(
            self._role_url(self.member_user.pk), {'role_id': self.contributor_role.pk}
        )
        self.assertEqual(response.status_code, 403)

    def test_remove_member_blocked_when_last_admin_is_via_group_membership(self):
        # Gap-closing coverage: user_has_role_on_object (the 403 gate, checked against
        # the PARENT catalog) grants Admin via group membership, not just direct
        # UserResourceBinding or superuser. Give member_user Admin via a SEPARATE group
        # bound to the parent catalog (so they pass the 403 gate through a
        # group-conferred role, not a direct binding or superuser), then also make
        # member_user an Admin member of self.group (bound to catalog_group) — their
        # ONLY Admin coverage on catalog_group itself. Removing them from self.group
        # must still be blocked by the last-admin guard on catalog_group.
        UserResourceBinding.objects.filter(
            content_type=ContentType.objects.get_for_model(Catalog), object_id=self.catalog.pk
        ).delete()
        parent_admin_group = AccessGroup.objects.create(name='ParentCatalogAdmins')
        catalog_ct = ContentType.objects.get_for_model(Catalog)
        GroupResourceBinding.objects.create(
            group=parent_admin_group, content_type=catalog_ct, object_id=self.catalog.pk
        )
        GroupMembership.objects.create(
            group=parent_admin_group, user=self.member_user, role=self.admin_role
        )
        GroupMembership.objects.create(
            group=self.group, user=self.member_user, role=self.admin_role
        )
        self.client.force_login(self.member_user)
        response = self.client.post(self._remove_url(self.member_user.pk))
        self.assertContains(response, 'would be left with no Admin')
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group, user=self.member_user, role=self.admin_role
            ).exists()
        )


class CatalogGroupCollaboratorMemberViewCrossResourceTest(TestCase):
    """Regression coverage for the cross-resource IDOR at the CatalogGroup level: being
    Admin of CatalogGroup A's parent catalog must never let you touch membership of a
    group that is bound only to CatalogGroup B, even though the URL's `cgid` is
    CatalogGroup A's own id.
    """

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.catalog_a_admin = User.objects.create_user(username='catAadmin', password='pass')
        self.victim_user = User.objects.create_user(username='victim', password='pass')

        self.catalog_a = make_catalog('Catalog A', user=self.catalog_a_admin)
        bind_user_as_admin(self.catalog_a_admin, self.catalog_a)
        self.catalog_group_a = make_catalog_group(self.catalog_a, 'Group A')

        self.catalog_b = make_catalog('Catalog B')
        self.catalog_group_b = make_catalog_group(self.catalog_b, 'Group B')
        self.group_b_only = AccessGroup.objects.create(name='TeamB-only')
        ct = ContentType.objects.get_for_model(CatalogGroup)
        GroupResourceBinding.objects.create(
            group=self.group_b_only, content_type=ct, object_id=self.catalog_group_b.pk
        )
        GroupMembership.objects.create(
            group=self.group_b_only, user=self.victim_user, role=self.viewer_role
        )

        # Attacker (catalog_a_admin, Admin of catalog A) targets CatalogGroup A's own
        # URL (their own cgid) but supplies CatalogGroup B's group id — group_b_only has
        # no binding to catalog_group_a.
        self.add_url = reverse(
            'catalog_group_access_group_member_add',
            args=[self.catalog_a.pk, self.catalog_group_a.pk, self.group_b_only.pk],
        )
        self.remove_url = reverse(
            'catalog_group_access_group_member_remove',
            args=[self.catalog_a.pk, self.catalog_group_a.pk, self.group_b_only.pk, self.victim_user.pk],
        )
        self.role_url = reverse(
            'catalog_group_access_group_member_role_update',
            args=[self.catalog_a.pk, self.catalog_group_a.pk, self.group_b_only.pk, self.victim_user.pk],
        )

    def test_add_member_on_unbound_group_is_rejected(self):
        self.client.force_login(self.catalog_a_admin)
        response = self.client.post(
            self.add_url,
            {'user_id': self.catalog_a_admin.pk, 'role_id': self.admin_role.pk},
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            GroupMembership.objects.filter(
                group=self.group_b_only, user=self.catalog_a_admin
            ).exists()
        )

    def test_remove_member_on_unbound_group_is_rejected(self):
        self.client.force_login(self.catalog_a_admin)
        response = self.client.post(self.remove_url)
        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group_b_only, user=self.victim_user, role=self.viewer_role
            ).exists()
        )

    def test_update_role_on_unbound_group_is_rejected(self):
        self.client.force_login(self.catalog_a_admin)
        response = self.client.post(self.role_url, {'role_id': self.admin_role.pk})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group_b_only, user=self.victim_user, role=self.viewer_role
            ).exists()
        )
