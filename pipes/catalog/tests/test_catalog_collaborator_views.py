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
        self.user = User.objects.create_user(username='admin', email='admin@example.com', password='pass')
        self.other = User.objects.create_user(username='other', email='other@example.com', password='pass')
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
        self.catalog_admin = User.objects.create_user(username='catadmin', email='catadmin@example.com', password='pass')
        self.other = User.objects.create_user(username='other', email='other@example.com', password='pass')
        self.member_user = User.objects.create_user(username='member', email='member@example.com', password='pass')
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
            self.add_url, {'email': self.member_user.email, 'role_id': self.contributor_role.pk}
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
            self.add_url, {'email': self.member_user.email, 'role_id': self.viewer_role.pk}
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
            self.add_url, {'email': self.other.email, 'role_id': self.viewer_role.pk}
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
        self.catalog_a_admin = User.objects.create_user(username='catAadmin', email='catAadmin@example.com', password='pass')
        self.victim_user = User.objects.create_user(username='victim', email='victim@example.com', password='pass')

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
            {'email': self.catalog_a_admin.email, 'role_id': self.admin_role.pk},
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


class CatalogGroupEscalationTest(TestCase):
    """Regression coverage for the attach-then-self-promote privilege escalation:

    1. Any user can create their own Catalog and become its Admin.
    2. Attach an arbitrary group (by guessed id) to that catalog.
    3. Use the resource-admin member-edit endpoint to add/promote themselves to Admin
       in that group.
    4. Thereby gain Admin on every OTHER resource the group is bound to.

    Step 2 is blocked unless the attacker is already a member of the group; step 3 is
    blocked unless the attacker is group-internal Admin or resource-admin on every
    other resource the group reaches.
    """

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.attacker = User.objects.create_user(username='attacker', email='attacker@example.com', password='pass')
        self.victim_admin = User.objects.create_user(username='victimadmin', email='victimadmin@example.com', password='pass')

        self.attacker_catalog = make_catalog('Attacker Catalog', user=self.attacker)
        bind_user_as_admin(self.attacker, self.attacker_catalog)
        self.attacker_catalog_group = make_catalog_group(self.attacker_catalog, 'Mine')

        self.victim_catalog = make_catalog('Victim Catalog', user=self.victim_admin)
        self.victim_group = AccessGroup.objects.create(name='VictimTeam')
        ct = ContentType.objects.get_for_model(Catalog)
        GroupResourceBinding.objects.create(
            group=self.victim_group, content_type=ct, object_id=self.victim_catalog.pk
        )
        GroupMembership.objects.create(
            group=self.victim_group, user=self.victim_admin, role=self.admin_role
        )

    def _catalog_ct(self):
        return ContentType.objects.get_for_model(Catalog)

    def test_attach_group_you_do_not_belong_to_is_rejected_catalog(self):
        self.client.force_login(self.attacker)
        response = self.client.post(
            reverse('catalog_access_group_add', args=[self.attacker_catalog.pk]),
            {'group_id': self.victim_group.pk},
        )
        self.assertContains(response, 'You must be a member of')
        self.assertFalse(
            GroupResourceBinding.objects.filter(
                group=self.victim_group, content_type=self._catalog_ct(),
                object_id=self.attacker_catalog.pk,
            ).exists()
        )

    def test_attach_group_you_do_not_belong_to_is_rejected_catalog_group(self):
        self.client.force_login(self.attacker)
        response = self.client.post(
            reverse(
                'catalog_group_access_group_add',
                args=[self.attacker_catalog.pk, self.attacker_catalog_group.pk],
            ),
            {'group_id': self.victim_group.pk},
        )
        self.assertContains(response, 'You must be a member of')
        self.assertFalse(
            GroupResourceBinding.objects.filter(
                group=self.victim_group,
                content_type=ContentType.objects.get_for_model(CatalogGroup),
                object_id=self.attacker_catalog_group.pk,
            ).exists()
        )

    def test_viewer_member_cannot_self_promote_via_own_catalog(self):
        # Attacker is a mere Viewer in victim_group — allowed to attach it to their own
        # catalog, but must NOT then be able to promote themselves to Admin through it,
        # because the group is also bound to victim_catalog where they are not Admin.
        GroupMembership.objects.create(
            group=self.victim_group, user=self.attacker, role=self.viewer_role
        )
        self.client.force_login(self.attacker)
        response = self.client.post(
            reverse('catalog_access_group_add', args=[self.attacker_catalog.pk]),
            {'group_id': self.victim_group.pk},
        )
        self.assertEqual(response.status_code, 200)

        response = self.client.post(
            reverse(
                'catalog_access_group_member_role_update',
                args=[self.attacker_catalog.pk, self.victim_group.pk, self.attacker.pk],
            ),
            {'role_id': self.admin_role.pk},
        )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.victim_group, user=self.attacker, role=self.viewer_role
            ).exists()
        )

    def test_viewer_member_cannot_self_promote_via_own_catalog_group(self):
        GroupMembership.objects.create(
            group=self.victim_group, user=self.attacker, role=self.viewer_role
        )
        GroupResourceBinding.objects.create(
            group=self.victim_group,
            content_type=ContentType.objects.get_for_model(CatalogGroup),
            object_id=self.attacker_catalog_group.pk,
        )
        self.client.force_login(self.attacker)
        response = self.client.post(
            reverse(
                'catalog_group_access_group_member_role_update',
                args=[
                    self.attacker_catalog.pk, self.attacker_catalog_group.pk,
                    self.victim_group.pk, self.attacker.pk,
                ],
            ),
            {'role_id': self.admin_role.pk},
        )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.victim_group, user=self.attacker, role=self.viewer_role
            ).exists()
        )

    def test_admin_on_every_bound_resource_can_edit_membership(self):
        # Positive control: if the acting user IS Admin on every resource the group
        # reaches, editing from either resource page is allowed.
        bind_user_as_admin(self.attacker, self.victim_catalog)
        GroupResourceBinding.objects.create(
            group=self.victim_group, content_type=self._catalog_ct(),
            object_id=self.attacker_catalog.pk,
        )
        member = User.objects.create_user(username='newbie', email='newbie@example.com', password='pass')
        self.client.force_login(self.attacker)
        response = self.client.post(
            reverse(
                'catalog_access_group_member_add',
                args=[self.attacker_catalog.pk, self.victim_group.pk],
            ),
            {'email': member.email, 'role_id': self.viewer_role.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            GroupMembership.objects.filter(group=self.victim_group, user=member).exists()
        )


class CatalogGroupCollaboratorCreateViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='admin', email='admin@example.com', password='pass')
        self.other = User.objects.create_user(username='other', email='other@example.com', password='pass')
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


class CatalogGroupCollaboratorCreateViewInlineRenderingTest(TestCase):
    """Dual-rendering coverage (ADR 0022): CatalogGroupCollaboratorCreateView (and its
    three siblings — CatalogGroupAccessGroupAddView/RevokeView,
    CatalogGroupCollaboratorMemberView) render different template shapes depending on
    whether the POST body includes `_render=inline` — the Curation page's inline access
    area (`partials/curation-section-access.html`) vs. catalog-detail.html's unchanged
    "Group Collaborators" modal (`partials/collaborators.html` -> `collaborators-unified.html`).
    """

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='admin', email='admin@example.com', password='pass')
        self.catalog = make_catalog('Cat', user=self.user)
        self.catalog_group = make_catalog_group(self.catalog, 'Group A')
        bind_user_as_admin(self.user, self.catalog)
        self.url = reverse(
            'catalog_group_access_group_create', args=[self.catalog.pk, self.catalog_group.pk]
        )

    def test_render_inline_marker_renders_inline_shape_not_modal_shape(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {'name': 'Some New Group', '_render': 'inline'})
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('access-area', content)
        # The inline shape's own "Create New Group"/"Attach Existing Group" controls open
        # modals (createGroupModal-/attachGroupModal-), rather than the unified panel's
        # inline forms — that's the actual distinguishing marker now, since both shapes
        # use the same "Attach Existing Group" copy.
        self.assertIn('createGroupModal-', content)
        self.assertIn('attachGroupModal-', content)
        # The re-rendered panel keeps the section's reminder-email button.
        self.assertIn('Send curation reminder email', content)
        self.assertIn(reverse('catalog_group_notify_curators_preview',
                              args=[self.catalog.pk, self.catalog_group.pk]), content)

    def test_no_render_marker_renders_modal_shape_not_inline_shape(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, {'name': 'Some New Group'})
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('Attach Existing Group', content)
        self.assertNotIn('access-area', content)
        self.assertNotIn('createGroupModal-', content)


class CatalogGroupCollaboratorMemberViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.contributor_role = make_role('Contributor', 2)
        self.viewer_role = make_role('Viewer', 1)
        self.catalog_admin = User.objects.create_user(username='catadmin', email='catadmin@example.com', password='pass')
        self.other = User.objects.create_user(username='other', email='other@example.com', password='pass')
        self.member_user = User.objects.create_user(username='member', email='member@example.com', password='pass')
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

    def test_add_member_requires_catalog_admin_not_group_admin(self):
        # catalog_admin is Admin of the parent Catalog but NOT a member of self.group at
        # all — the add must still succeed, proving the gate is parent-catalog-resource-
        # admin, not group-internal-admin.
        self.assertFalse(
            GroupMembership.objects.filter(group=self.group, user=self.catalog_admin).exists()
        )
        self.client.force_login(self.catalog_admin)
        response = self.client.post(
            self.add_url, {'email': self.member_user.email, 'role_id': self.contributor_role.pk}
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
            self.add_url, {'email': self.member_user.email, 'role_id': self.viewer_role.pk}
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
            self.add_url, {'email': self.other.email, 'role_id': self.viewer_role.pk}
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

    def test_non_admin_curator_can_be_removed_from_catalog_group_only_group(self):
        # A group bound ONLY to a CatalogGroup has no Admin coverage there to begin with
        # (CatalogGroup has no own-admin concept). Removing a non-Admin member can't be
        # what removes coverage, so it must not be blocked.
        curator_role = make_role('Curator', 4)
        GroupMembership.objects.create(group=self.group, user=self.member_user, role=curator_role)
        self.client.force_login(self.catalog_admin)
        response = self.client.post(self._remove_url(self.member_user.pk))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'would be left with no Admin')
        self.assertFalse(
            GroupMembership.objects.filter(group=self.group, user=self.member_user).exists()
        )

    def test_non_admin_curator_can_be_demoted_in_catalog_group_only_group(self):
        curator_role = make_role('Curator', 4)
        GroupMembership.objects.create(group=self.group, user=self.member_user, role=curator_role)
        self.client.force_login(self.catalog_admin)
        response = self.client.post(
            self._role_url(self.member_user.pk), {'role_id': self.viewer_role.pk}
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'would be left with no Admin')
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group, user=self.member_user, role=self.viewer_role
            ).exists()
        )

    def test_demoting_only_admin_of_group_also_bound_to_catalog_still_blocked(self):
        # Legitimate case: the group is ALSO bound to the parent Catalog, where this
        # membership is the Catalog's only Admin coverage — demotion must still be blocked.
        UserResourceBinding.objects.filter(
            content_type=ContentType.objects.get_for_model(Catalog), object_id=self.catalog.pk
        ).delete()
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ContentType.objects.get_for_model(Catalog),
            object_id=self.catalog.pk,
        )
        GroupMembership.objects.create(group=self.group, user=self.member_user, role=self.admin_role)
        superuser = User.objects.create_superuser(username='root3', password='pass')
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


class CatalogGroupCollaboratorMemberViewCrossResourceTest(TestCase):
    """Regression coverage for the cross-resource IDOR at the CatalogGroup level: being
    Admin of CatalogGroup A's parent catalog must never let you touch membership of a
    group that is bound only to CatalogGroup B, even though the URL's `cgid` is
    CatalogGroup A's own id.
    """

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.catalog_a_admin = User.objects.create_user(username='catAadmin', email='catAadmin@example.com', password='pass')
        self.victim_user = User.objects.create_user(username='victim', email='victim@example.com', password='pass')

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
            {'email': self.catalog_a_admin.email, 'role_id': self.admin_role.pk},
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


class CollaboratorPanelErrorRerenderTest(TestCase):
    """An HTMX error response must re-render the full panel — "+ New Group", inline
    role <select>, remove buttons, "Add member", and (for a CatalogGroup) the
    parent-Catalog-inherited is_admin — not a stripped-down one.
    """

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.catalog_admin = User.objects.create_user(username='catadmin', email='catadmin@example.com', password='pass')
        self.member_user = User.objects.create_user(username='member', email='member@example.com', password='pass')
        self.catalog = make_catalog('Cat', user=self.catalog_admin)
        bind_user_as_admin(self.catalog_admin, self.catalog)
        self.catalog_group = make_catalog_group(self.catalog, 'Group A')
        self.group = AccessGroup.objects.create(name='TeamA')
        GroupMembership.objects.create(group=self.group, user=self.member_user, role=self.viewer_role)

    def _assert_full_admin_panel(self, response, attach_url, create_url):
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('alert-danger', content)
        self.assertIn('Create &amp; Attach Group', content)
        self.assertIn(f'hx-post="{create_url}"', content)
        self.assertIn(f'hx-post="{attach_url}"', content)
        self.assertIn('Unbind group', content)
        self.assertIn('<select name="role_id"', content)
        self.assertIn('title="Remove member"', content)
        self.assertIn('name="email"', content)
        self.assertNotIn('Search by email', content)

    def test_catalog_member_view_error_keeps_full_panel(self):
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ContentType.objects.get_for_model(Catalog),
            object_id=self.catalog.pk,
        )
        self.client.force_login(self.catalog_admin)
        response = self.client.post(
            reverse('catalog_access_group_member_add', args=[self.catalog.pk, self.group.pk]),
            {'email': self.member_user.email, 'role_id': self.viewer_role.pk},
        )
        self.assertContains(response, 'already a member')
        self._assert_full_admin_panel(
            response,
            attach_url=reverse('catalog_access_group_add', args=[self.catalog.pk]),
            create_url=reverse('catalog_access_group_create', args=[self.catalog.pk]),
        )

    def test_catalog_group_member_view_error_keeps_full_panel_for_parent_catalog_admin(self):
        # catalog_admin is a plain (non-superuser) Admin of the parent Catalog with no own
        # binding on the CatalogGroup — is_admin must still come back True.
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ContentType.objects.get_for_model(CatalogGroup),
            object_id=self.catalog_group.pk,
        )
        self.client.force_login(self.catalog_admin)
        response = self.client.post(
            reverse(
                'catalog_group_access_group_member_add',
                args=[self.catalog.pk, self.catalog_group.pk, self.group.pk],
            ),
            {'email': self.member_user.email, 'role_id': self.viewer_role.pk},
        )
        self.assertContains(response, 'already a member')
        self._assert_full_admin_panel(
            response,
            attach_url=reverse(
                'catalog_group_access_group_add', args=[self.catalog.pk, self.catalog_group.pk]
            ),
            create_url=reverse(
                'catalog_group_access_group_create', args=[self.catalog.pk, self.catalog_group.pk]
            ),
        )

    def test_catalog_group_create_view_error_attach_form_targets_add_endpoint(self):
        GroupResourceBinding.objects.create(
            group=self.group, content_type=ContentType.objects.get_for_model(CatalogGroup),
            object_id=self.catalog_group.pk,
        )
        self.client.force_login(self.catalog_admin)
        response = self.client.post(
            reverse(
                'catalog_group_access_group_create', args=[self.catalog.pk, self.catalog_group.pk]
            ),
            {'name': ''},
        )
        self.assertContains(response, 'Please enter a group name')
        self._assert_full_admin_panel(
            response,
            attach_url=reverse(
                'catalog_group_access_group_add', args=[self.catalog.pk, self.catalog_group.pk]
            ),
            create_url=reverse(
                'catalog_group_access_group_create', args=[self.catalog.pk, self.catalog_group.pk]
            ),
        )
