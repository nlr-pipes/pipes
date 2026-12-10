# pipes/access/tests/test_views.py
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogGroup
from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity, EntityVersion


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_group(name, owner, role):
    group = AccessGroup.objects.create(name=name)
    GroupMembership.objects.create(user=owner, group=group, role=role)
    return group


class AccessGroupListViewTest(TestCase):
    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='owner', email='owner@example.com', password='pass')
        self.other = User.objects.create_user(username='other', email='other@example.com', password='pass')

    def test_unauthenticated_redirects(self):
        self.assertEqual(self.client.get(reverse('access_group_list')).status_code, 302)

    def test_only_shows_groups_user_is_member_of(self):
        my_group = make_group('Mine', self.user, self.admin_role)
        make_group('Theirs', self.other, self.admin_role)
        self.client.force_login(self.user)
        groups = list(self.client.get(reverse('access_group_list')).context['access_groups'])
        self.assertIn(my_group, groups)
        self.assertNotIn(AccessGroup.objects.get(name='Theirs'), groups)


class AccessGroupCreateViewTest(TestCase):
    def setUp(self):
        make_role('Admin', 5)
        self.user = User.objects.create_user(username='owner', email='owner@example.com', password='pass')

    def test_get_renders_form(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('access_group_create')).status_code, 200)

    def test_post_creates_group_and_adds_creator_as_admin(self):
        self.client.force_login(self.user)
        resp = self.client.post(reverse('access_group_create'), {'name': 'New Group', 'description': 'Desc'})
        self.assertEqual(resp.status_code, 302)
        group = AccessGroup.objects.get(name='New Group')
        self.assertTrue(
            GroupMembership.objects.filter(user=self.user, group=group, role__name='Admin').exists()
        )

    def test_post_missing_name_rerenders_form(self):
        self.client.force_login(self.user)
        resp = self.client.post(reverse('access_group_create'), {'name': ''})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'required')


class AccessGroupDetailViewTest(TestCase):
    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.editor_role = make_role('Editor', 3)
        self.admin_role = make_role('Admin', 5)
        self.owner = User.objects.create_user(username='owner', email='owner@example.com', password='pass')
        self.member = User.objects.create_user(username='member', email='member@example.com', password='pass')
        self.outsider = User.objects.create_user(username='outsider', email='outsider@example.com', password='pass')
        self.group = make_group('GRP', self.owner, self.admin_role)

    def test_owner_can_view(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse('access_group_detail', args=[self.group.pk])).status_code, 200)

    def test_outsider_gets_403(self):
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('access_group_detail', args=[self.group.pk])).status_code, 403)

    def test_member_table_shows_organization_and_plain_email_add_form(self):
        from pipes.accounts.models import Organization, UserProfile
        org = Organization.objects.create(name='Acme Energy')
        UserProfile.objects.create(user=self.owner, organization=org)
        self.client.force_login(self.owner)
        resp = self.client.get(reverse('access_group_detail', args=[self.group.pk]))
        self.assertContains(resp, 'Organization')
        self.assertContains(resp, 'Acme Energy')
        self.assertContains(resp, 'name="email"')
        self.assertNotContains(resp, 'Search by email')
        self.assertNotContains(resp, reverse('access_user_search'))

    def test_add_member_creates_group_membership_with_role(self):
        self.client.force_login(self.owner)
        resp = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'email': self.member.email, 'role_id': self.viewer_role.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(GroupMembership.objects.filter(
            user=self.member, group=self.group, role=self.viewer_role
        ).exists())

    def test_add_member_without_role_id_returns_error(self):
        self.client.force_login(self.owner)
        resp = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'email': self.member.email},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(GroupMembership.objects.filter(user=self.member, group=self.group).exists())

    def test_remove_member_deletes_group_membership(self):
        GroupMembership.objects.create(user=self.member, group=self.group, role=self.viewer_role)
        self.client.force_login(self.owner)
        resp = self.client.post(
            reverse('access_group_member_remove', args=[self.group.pk, self.member.pk]),
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(GroupMembership.objects.filter(user=self.member, group=self.group).exists())

    def test_update_member_role(self):
        GroupMembership.objects.create(user=self.member, group=self.group, role=self.viewer_role)
        self.client.force_login(self.owner)
        resp = self.client.post(
            reverse('access_group_member_role_update', args=[self.group.pk, self.member.pk]),
            {'role_id': self.editor_role.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            GroupMembership.objects.get(user=self.member, group=self.group).role,
            self.editor_role,
        )

    def test_non_owner_cannot_add_member(self):
        self.client.force_login(self.outsider)
        resp = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'email': self.member.email, 'role_id': self.viewer_role.pk},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(resp.status_code, 403)

    def test_unauthenticated_cannot_add_member(self):
        resp = self.client.post(
            reverse('access_group_member_add', args=[self.group.pk]),
            {'email': self.member.email, 'role_id': self.viewer_role.pk},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/account/login/', resp['Location'])


class AccessGroupDeleteViewTest(TestCase):
    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.owner = User.objects.create_user(username='owner2', email='owner2@example.com', password='pass')
        self.other = User.objects.create_user(username='other2', email='other2@example.com', password='pass')
        self.group = make_group('GRP2', self.owner, self.admin_role)

    def test_owner_can_delete_unbound_group(self):
        self.client.force_login(self.owner)
        resp = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(AccessGroup.objects.filter(pk=self.group.pk).exists())

    def test_delete_blocked_when_group_has_bindings(self):
        record = ConfigRecord.objects.create(name='cfg', format='TOML', created_by=self.owner)
        ct = ContentType.objects.get_for_model(ConfigRecord)
        GroupResourceBinding.objects.create(group=self.group, content_type=ct, object_id=record.pk)
        self.client.force_login(self.owner)
        resp = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'bound to the following')
        self.assertTrue(AccessGroup.objects.filter(pk=self.group.pk).exists())

    def test_non_owner_gets_403(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(reverse('access_group_delete', args=[self.group.pk])).status_code, 403)

    def test_delete_blocked_lists_bound_catalog_with_link_and_roles(self):
        catalog = Catalog.objects.create(name='Cat A', created_by=self.owner)
        ct = ContentType.objects.get_for_model(Catalog)
        GroupResourceBinding.objects.create(group=self.group, content_type=ct, object_id=catalog.pk)
        self.client.force_login(self.owner)
        resp = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, catalog.name)
        self.assertContains(resp, reverse('catalog_detail', args=[catalog.pk]))
        self.assertContains(resp, 'Admin')

    def test_delete_blocked_lists_bound_catalog_group_linked_to_parent_catalog(self):
        catalog = Catalog.objects.create(name='Cat B', created_by=self.owner)
        catalog_group = CatalogGroup.objects.create(catalog=catalog, name='Group B')
        ct = ContentType.objects.get_for_model(CatalogGroup)
        GroupResourceBinding.objects.create(group=self.group, content_type=ct, object_id=catalog_group.pk)
        self.client.force_login(self.owner)
        resp = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, catalog_group.name)
        self.assertContains(resp, reverse('catalog_detail', args=[catalog.pk]))
        self.assertContains(resp, 'Admin')

    def test_delete_blocked_mixed_catalog_and_catalog_group_bindings_both_listed(self):
        catalog = Catalog.objects.create(name='Cat C', created_by=self.owner)
        catalog_group = CatalogGroup.objects.create(catalog=catalog, name='Group C')
        catalog_ct = ContentType.objects.get_for_model(Catalog)
        catalog_group_ct = ContentType.objects.get_for_model(CatalogGroup)
        GroupResourceBinding.objects.create(group=self.group, content_type=catalog_ct, object_id=catalog.pk)
        GroupResourceBinding.objects.create(group=self.group, content_type=catalog_group_ct, object_id=catalog_group.pk)
        self.client.force_login(self.owner)
        resp = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, catalog.name)
        self.assertContains(resp, catalog_group.name)
        self.assertEqual(len(resp.context['bound_resources']), 2)

    def test_delete_blocked_lists_bound_ungrouped_scope_linked_to_curation_page(self):
        from pipes.catalog.models import CatalogUngroupedScope

        catalog = Catalog.objects.create(name='Cat UG', created_by=self.owner)
        scope = CatalogUngroupedScope.objects.create(catalog=catalog)
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=self.group, content_type=ct, object_id=scope.pk)
        self.client.force_login(self.owner)
        resp = self.client.post(reverse('access_group_delete', args=[self.group.pk]))
        self.assertEqual(resp.status_code, 200)
        bound = resp.context['bound_resources']
        self.assertEqual(len(bound), 1)
        self.assertEqual(bound[0]['url'], reverse('catalog_detail', args=[catalog.pk]))


class AccessGroupUpdateViewTest(TestCase):
    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.viewer_role = make_role('Viewer', 1)
        self.owner = User.objects.create_user(username='owner3', email='owner3@example.com', password='pass')
        self.viewer_member = User.objects.create_user(username='viewer_member', email='viewer_member@example.com', password='pass')
        self.outsider = User.objects.create_user(username='outsider3', email='outsider3@example.com', password='pass')
        self.group = make_group('GRP3', self.owner, self.admin_role)
        GroupMembership.objects.create(user=self.viewer_member, group=self.group, role=self.viewer_role)

    def test_owner_can_get_edit_form(self):
        self.client.force_login(self.owner)
        resp = self.client.get(reverse('access_group_update', args=[self.group.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['name'], 'GRP3')

    def test_owner_can_update_name_and_description(self):
        self.client.force_login(self.owner)
        resp = self.client.post(
            reverse('access_group_update', args=[self.group.pk]),
            {'name': 'Renamed Group', 'description': 'New description'},
        )
        self.assertEqual(resp.status_code, 302)
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, 'Renamed Group')
        self.assertEqual(self.group.description, 'New description')

    def test_post_missing_name_rerenders_form_without_saving(self):
        self.client.force_login(self.owner)
        resp = self.client.post(
            reverse('access_group_update', args=[self.group.pk]),
            {'name': '', 'description': 'whatever'},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'required')
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, 'GRP3')

    def test_viewer_level_member_gets_403(self):
        self.client.force_login(self.viewer_member)
        resp = self.client.get(reverse('access_group_update', args=[self.group.pk]))
        self.assertEqual(resp.status_code, 403)

    def test_non_member_gets_403(self):
        self.client.force_login(self.outsider)
        resp = self.client.post(
            reverse('access_group_update', args=[self.group.pk]),
            {'name': 'Hijacked', 'description': ''},
        )
        self.assertEqual(resp.status_code, 403)
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, 'GRP3')

    def test_unauthenticated_redirects(self):
        resp = self.client.get(reverse('access_group_update', args=[self.group.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/account/login/', resp['Location'])


def make_project(name, user=None):
    e = Entity.objects.create(family='default', kind='project', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'title': '', 'description': '',
                  'owner': {'first_name': '', 'last_name': '', 'email': '', 'organization': ''},
                  'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31'},
    )
    return e


class AccessRoleListViewTest(TestCase):

    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.editor_role = make_role('Editor', 3)
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='ruser', email='ruser@example.com', password='pass')
        self.other = User.objects.create_user(username='rother', email='rother@example.com', password='pass')
        self.client.force_login(self.user)

    def _project_ct(self):
        return ContentType.objects.get_for_model(Entity)

    def test_unauthenticated_redirects(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse('access_role_list')).status_code, 302)

    def test_returns_200(self):
        self.assertEqual(self.client.get(reverse('access_role_list')).status_code, 200)

    def test_empty_state_when_no_bindings(self):
        response = self.client.get(reverse('access_role_list'))
        self.assertEqual(response.context['project_groups'], [])

    def test_direct_binding_appears(self):
        project = make_project('Alpha', self.user)
        ct = self._project_ct()
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=project.pk, role=self.admin_role
        )
        response = self.client.get(reverse('access_role_list'))
        pgs = response.context['project_groups']
        self.assertEqual(len(pgs), 1)
        self.assertEqual(pgs[0]['project'].pk, project.pk)
        self.assertEqual(pgs[0]['rowspan'], 1)
        self.assertEqual(pgs[0]['rows'][0]['group_label'], 'Direct')
        self.assertEqual(pgs[0]['rows'][0]['role'].name, 'Admin')

    def test_group_binding_appears(self):
        project = make_project('Beta', self.user)
        ct = self._project_ct()
        group = make_group('GroupB', self.user, self.editor_role)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=project.pk)
        response = self.client.get(reverse('access_role_list'))
        pgs = response.context['project_groups']
        self.assertEqual(len(pgs), 1)
        self.assertEqual(pgs[0]['rows'][0]['group_label'], 'GroupB')
        self.assertEqual(pgs[0]['rows'][0]['role'].name, 'Editor')

    def test_two_groups_same_project_merged_rowspan(self):
        project = make_project('Gamma', self.user)
        ct = self._project_ct()
        g1 = make_group('GOne', self.user, self.viewer_role)
        g2 = AccessGroup.objects.create(name='GTwo')
        GroupMembership.objects.create(user=self.user, group=g2, role=self.editor_role)
        GroupResourceBinding.objects.create(group=g1, content_type=ct, object_id=project.pk)
        GroupResourceBinding.objects.create(group=g2, content_type=ct, object_id=project.pk)
        response = self.client.get(reverse('access_role_list'))
        pgs = response.context['project_groups']
        self.assertEqual(len(pgs), 1)
        self.assertEqual(pgs[0]['rowspan'], 2)
        self.assertEqual(len(pgs[0]['rows']), 2)

    def test_does_not_show_other_users_bindings(self):
        project = make_project('Delta', self.other)
        ct = self._project_ct()
        UserResourceBinding.objects.create(
            user=self.other, content_type=ct, object_id=project.pk, role=self.admin_role
        )
        response = self.client.get(reverse('access_role_list'))
        self.assertEqual(response.context['project_groups'], [])

    def test_direct_and_group_binding_both_shown(self):
        project = make_project('Epsilon', self.user)
        ct = self._project_ct()
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=project.pk, role=self.admin_role
        )
        group = make_group('GEps', self.user, self.viewer_role)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=project.pk)
        response = self.client.get(reverse('access_role_list'))
        pgs = response.context['project_groups']
        self.assertEqual(len(pgs), 1)
        self.assertEqual(pgs[0]['rowspan'], 2)
        labels = [r['group_label'] for r in pgs[0]['rows']]
        self.assertIn('Direct', labels)
        self.assertIn('GEps', labels)

    def test_excludes_non_default_family_projects(self):
        non_default = Entity.objects.create(family='gsc', kind='project', name='GscProj', created_by=self.user)
        EntityVersion.objects.create(
            entity=non_default, version=1, is_current=True,
            metadata={'name': 'GscProj', 'title': '', 'description': '',
                      'owner': {'first_name': '', 'last_name': '', 'email': '', 'organization': ''},
                      'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31'},
        )
        ct = self._project_ct()
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=non_default.pk, role=self.admin_role
        )
        response = self.client.get(reverse('access_role_list'))
        self.assertEqual(response.context['project_groups'], [])


class AccessRoleListViewCatalogUngroupedTest(TestCase):

    def setUp(self):
        from pipes.catalog.models import Catalog, CatalogUngroupedScope

        self.curator_role = make_role('Curator', 4)
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='cruser', email='cruser@example.com', password='pass')
        self.catalog = Catalog.objects.create(name='Cat Roles UG')
        self.scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        self.group = make_group('UGRolesGroup', self.user, self.curator_role)
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=self.group, content_type=ct, object_id=self.scope.pk)
        self.client.force_login(self.user)

    def test_ungrouped_scope_grant_appears_in_catalog_roles(self):
        response = self.client.get(reverse('mycatalog_access_role_list'))
        groups = response.context['catalog_role_groups']
        self.assertEqual(len(groups), 1)
        role_names = {row['role'].name for row in groups[0]['rows']}
        self.assertIn('Curator', role_names)
