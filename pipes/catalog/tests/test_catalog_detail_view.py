from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem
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


def bind_group_to_catalog(group, catalog):
    ct = ContentType.objects.get_for_model(Catalog)
    GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=catalog.pk)


def bind_group_to_catalog_group(group, catalog_group):
    ct = ContentType.objects.get_for_model(CatalogGroup)
    GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=catalog_group.pk)


class CatalogDetailViewTest(TestCase):

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.user = User.objects.create_user(username='owner', password='pass')
        self.other = User.objects.create_user(username='stranger', password='pass')
        self.catalog = make_catalog('MyCatalog', is_public=False, user=self.user)
        bind_user_as_admin(self.user, self.catalog)
        self.url = reverse('catalog_detail', args=[self.catalog.pk])

    def test_login_required(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_owner_can_access(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_unauthorized_user_gets_404(self):
        self.client.force_login(self.other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 404)

    def test_public_catalog_visible_to_any_user(self):
        pub = make_catalog('PubCat', is_public=True)
        url = reverse('catalog_detail', args=[pub.pk])
        self.client.force_login(self.other)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_is_admin_true_for_owner(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertTrue(response.context['is_admin'])

    def test_is_admin_false_for_other(self):
        pub = make_catalog('PubCat2', is_public=True)
        url = reverse('catalog_detail', args=[pub.pk])
        self.client.force_login(self.other)
        response = self.client.get(url)
        self.assertFalse(response.context['is_admin'])

    def test_groups_with_items_in_context(self):
        item = make_catalog_item('ModelA', user=self.user)
        self.catalog.items.add(item)
        group = CatalogGroup.objects.create(catalog=self.catalog, name='GroupA', order=1)
        group.items.add(item)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        gwi = response.context['groups_with_items']
        self.assertEqual(len(gwi), 1)
        self.assertEqual(gwi[0]['group'], group)
        self.assertIn(item, gwi[0]['items'])

    def test_ungrouped_items_in_context(self):
        item = make_catalog_item('ModelB', user=self.user)
        self.catalog.items.add(item)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertIn(item, response.context['ungrouped_items'])

    def test_all_visible_items_in_context(self):
        item = make_catalog_item('ModelC', user=self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=item.entity.pk,
            role=self.admin_role,
        )
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertIn(item, response.context['all_visible_items'])

    def test_collab_create_url_in_context(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertIn('collab_create_url', response.context)

    def test_group_binding_carries_members_and_roles(self):
        item = make_catalog_item('X', user=self.user)
        self.catalog.items.add(item)
        group = AccessGroup.objects.create(name='G')
        GroupResourceBinding.objects.create(
            group=group, content_type=ContentType.objects.get_for_model(Catalog), object_id=self.catalog.pk,
        )
        GroupMembership.objects.create(user=self.user, group=group, role=self.admin_role)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        binding = response.context['group_bindings'][0]
        self.assertEqual(len(binding.members), 1)
        self.assertTrue(hasattr(binding.members[0], 'remove_url'))

    def test_user_groups_empty_when_admin_belongs_to_no_groups(self):
        # The acting admin (self.user, bound as Catalog Admin via UserResourceBinding,
        # not via any AccessGroup membership) belongs to zero AccessGroups. "Attach
        # Existing Group"'s picker queryset must come back empty without erroring, and
        # the page must still return 200 with collab_create_url present (so "+ New
        # Group" still works).
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['user_groups']), [])
        self.assertIn('collab_create_url', response.context)

    def test_is_curator_true_for_admin(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertTrue(response.context['is_curator'])

    def test_is_curator_true_for_plain_catalog_wide_curator(self):
        make_role('Curator', 4)
        curator_user = User.objects.create_user(username='curator', password='pass')
        group = AccessGroup.objects.create(name='Curation Team')
        ct = ContentType.objects.get_for_model(Catalog)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=self.catalog.pk)
        GroupMembership.objects.create(
            user=curator_user, group=group, role=AccessRole.objects.get(name='Curator'),
        )
        self.client.force_login(curator_user)
        response = self.client.get(self.url)
        self.assertTrue(response.context['is_curator'])

    def test_is_curator_false_for_plain_viewer(self):
        pub = make_catalog('PubCat3', is_public=True)
        url = reverse('catalog_detail', args=[pub.pk])
        self.client.force_login(self.other)
        response = self.client.get(url)
        self.assertFalse(response.context['is_curator'])

    def test_group_scoped_curator_does_not_see_other_groups_uncurated_items(self):
        # Regression: a CatalogGroup-scoped curator must see their own group's
        # not-yet-curated items but NOT another group's — curator scoping is
        # per-section here too, same as the browse page.
        from pipes.catalog.models import CatalogCurationItem

        self.catalog.is_public = True
        self.catalog.save()

        group_a = CatalogGroup.objects.create(catalog=self.catalog, name='GroupA', order=1)
        group_b = CatalogGroup.objects.create(catalog=self.catalog, name='GroupB', order=2)
        item_a = make_catalog_item('item-a', user=self.user)
        item_b = make_catalog_item('item-b', user=self.user)
        self.catalog.items.add(item_a, item_b)
        group_a.items.add(item_a)
        group_b.items.add(item_b)
        # Neither item has a CURATED CatalogCurationItem row — both uncurated.

        make_role('Curator', 4)
        curator_role = AccessRole.objects.get(name='Curator')
        group_a_curators = AccessGroup.objects.create(name='Group A Curators')
        ct_cg = ContentType.objects.get_for_model(CatalogGroup)
        GroupResourceBinding.objects.create(group=group_a_curators, content_type=ct_cg, object_id=group_a.pk)
        GroupMembership.objects.create(user=self.other, group=group_a_curators, role=curator_role)

        self.client.force_login(self.other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        gw_by_name = {gd['group'].name: gd['items'] for gd in response.context['groups_with_items']}
        self.assertIn(item_a, gw_by_name['GroupA'])
        self.assertNotIn(item_b, gw_by_name.get('GroupB', []))
        # Regression B: item_b must not leak into Ungrouped either — Group B
        # is omitted from groups_with_items (the curator has no grant there),
        # but its items must still count as "grouped" so they are excluded
        # from the ungrouped query, not misclassified as ungrouped.
        self.assertNotIn(item_b, response.context['ungrouped_items'])
        self.assertNotContains(response, 'item-b')

    def test_item_edit_form_hidden_is_public_input_matches_catalog_state(self):
        """Regression: catalog-detail.html's item-editing form (catalog-edit-form)
        carries its own hidden is_public input, separate from the dedicated
        visibility-form's radio buttons. It must render 'public'/'private'
        (matching CatalogUpdateView.post()'s expected POST value) rather than
        a stale 'on'/absent checkbox value — otherwise every item add/remove
        on an already-public catalog silently flips it back to private."""
        self.catalog.is_public = True
        self.catalog.save(update_fields=['is_public'])
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertContains(response, '<input type="hidden" name="is_public" value="public">')


class CatalogDetailViewVisibilityTierTest(TestCase):
    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        make_role('Curator', 4)
        self.admin_user = User.objects.create_user(username='admin9', password='pass')
        self.curator_user = User.objects.create_user(username='curator9', password='pass')
        self.viewer = User.objects.create_user(username='viewer9', password='pass')
        self.catalog = make_catalog('Cat V', is_public=True, user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        from pipes.catalog.models import CatalogGroup
        from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
        from django.contrib.contenttypes.models import ContentType
        self.group = CatalogGroup.objects.create(catalog=self.catalog, name='G1', order=1)
        curator_group = AccessGroup.objects.create(name='Curators of G1')
        GroupResourceBinding.objects.create(
            group=curator_group, content_type=ContentType.objects.get_for_model(CatalogGroup),
            object_id=self.group.pk,
        )
        GroupMembership.objects.create(
            user=self.curator_user, group=curator_group, role=AccessRole.objects.get(name='Curator'),
        )
        self.url = reverse('catalog_detail', args=[self.catalog.pk])

    def test_plain_viewer_with_no_grant_sees_read_only_200_not_403(self):
        self.client.force_login(self.viewer)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['is_viewer_only'])
        self.assertFalse(response.context['is_admin'])

    def test_scoped_curator_sees_only_their_section(self):
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['is_viewer_only'])
        gwi = response.context['groups_with_items']
        self.assertEqual(len(gwi), 1)
        self.assertEqual(gwi[0]['group'], self.group)
        self.assertTrue(gwi[0]['can_curate'])
        self.assertIn('access', gwi[0])

    def test_scoped_curator_access_panel_is_read_only(self):
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url)
        gwi = response.context['groups_with_items']
        self.assertFalse(gwi[0]['access']['is_admin'])

    def test_user_with_no_visibility_at_all_gets_404(self):
        private_catalog = make_catalog('Cat Priv', is_public=False, user=self.admin_user)
        bind_user_as_admin(self.admin_user, private_catalog)
        url = reverse('catalog_detail', args=[private_catalog.pk])
        self.client.force_login(self.viewer)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_scoped_curator_access_panel_has_own_group_binding_populated(self):
        """Porting CatalogGroupScopedCurationNonAdminAccessTest's intent: a
        non-admin scoped curator must see their own group's access dict
        read-only, with group_bindings actually populated (not just an empty
        access dict), confirming the view's access-building gate is
        is_admin-or-can_curate rather than is_admin-only."""
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url)
        gwi = response.context['groups_with_items']
        self.assertEqual(len(gwi[0]['access']['group_bindings']), 1)
        self.assertEqual(gwi[0]['access']['group_bindings'][0].group.name, 'Curators of G1')

    def test_plain_viewer_does_not_see_uncurated_item_in_group(self):
        """Regression A: a plain authenticated viewer (no admin, no curator
        grant anywhere on this public catalog) must not see an uncurated
        item's name anywhere on the page, even though the group itself is
        shown to them read-only."""
        item = make_catalog_item('secret-uncurated-model', user=self.admin_user)
        self.catalog.items.add(item)
        self.group.items.add(item)
        # No CatalogCurationItem row set to CURATED — item stays uncurated.
        self.client.force_login(self.viewer)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        gwi = {gd['group'].name: gd['items'] for gd in response.context['groups_with_items']}
        self.assertIn('G1', gwi)
        self.assertNotIn(item, gwi['G1'])
        self.assertNotContains(response, 'secret-uncurated-model')

    def test_plain_viewer_sees_curated_item_in_group(self):
        from pipes.catalog.models import CatalogCurationItem

        item = make_catalog_item('visible-curated-model', user=self.admin_user)
        self.catalog.items.add(item)
        self.group.items.add(item)
        CatalogCurationItem.objects.filter(catalog=self.catalog, item=item).update(
            status=CatalogCurationItem.Status.CURATED
        )
        self.client.force_login(self.viewer)
        response = self.client.get(self.url)
        gwi = {gd['group'].name: gd['items'] for gd in response.context['groups_with_items']}
        self.assertIn(item, gwi['G1'])
        self.assertContains(response, 'visible-curated-model')

    def test_plain_viewer_does_not_see_uncurated_ungrouped_item(self):
        item = make_catalog_item('secret-ungrouped-model', user=self.admin_user)
        self.catalog.items.add(item)
        self.client.force_login(self.viewer)
        response = self.client.get(self.url)
        self.assertNotIn(item, response.context['ungrouped_items'])
        self.assertNotContains(response, 'secret-ungrouped-model')

    def test_scoped_curator_with_no_grant_on_ungrouped_sees_no_ungrouped_section(self):
        """Regression B's companion: a Group-scoped (not catalog-wide) curator
        with no CatalogUngroupedScope grant must see NO Ungrouped section at
        all — no card, nothing in ungrouped_items — per decision 5's "other
        sections are omitted entirely for a scoped-only curator" rule."""
        item = make_catalog_item('ungrouped-model-x', user=self.admin_user)
        self.catalog.items.add(item)
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url)
        self.assertEqual(response.context['ungrouped_items'], [])
        self.assertNotContains(response, 'ungrouped-model-x')

    def test_catalog_wide_collaborators_card_hidden_from_scoped_curator(self):
        """Important #3: the catalog-wide Collaborators card is admin-only —
        a scoped (non-admin) curator must not see it."""
        self.client.force_login(self.curator_user)
        response = self.client.get(self.url)
        self.assertNotContains(response, 'People granted access to view or edit this catalog.')

    def test_catalog_wide_collaborators_card_visible_to_plain_viewer(self):
        """The pre-merge plain-viewer tier always saw the catalog-wide
        Collaborators card (read-only) — this must not regress."""
        self.client.force_login(self.viewer)
        response = self.client.get(self.url)
        self.assertContains(response, 'People granted access to view or edit this catalog.')

    def test_catalog_wide_collaborators_card_visible_to_admin(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        self.assertContains(response, 'People granted access to view or edit this catalog.')


class CatalogDetailViewUngroupedAccessTest(TestCase):
    """Porting CatalogUngroupedScopeCurationViewTest's intent onto the merged
    page: the Ungrouped section's access panel is exposed via the
    `ungrouped_access` context key, present-but-empty for an admin even with
    no persisted CatalogUngroupedScope row yet (the '+ Access Group'
    empty-state callout), and populated/read-only for a non-admin ungrouped-
    scope curator."""

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        make_role('Curator', 4)
        self.admin_user = User.objects.create_user(username='admin13', password='pass')
        self.catalog = make_catalog('Cat UG', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.url = reverse('catalog_detail', args=[self.catalog.pk])

    def test_admin_sees_empty_access_key_when_no_scope_row_exists(self):
        from pipes.catalog.models import CatalogUngroupedScope

        self.assertFalse(CatalogUngroupedScope.objects.filter(catalog=self.catalog).exists())
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        self.assertIn('ungrouped_access', response.context)
        self.assertEqual(response.context['ungrouped_access']['group_bindings'], [])
        self.assertTrue(response.context['ungrouped_access']['is_admin'])
        html = response.content.decode()
        self.assertIn('No access group attached', html)
        self.assertIn('Create &amp; Attach', html)

    def test_non_admin_ungrouped_curator_sees_section_readonly(self):
        from pipes.catalog.models import CatalogUngroupedScope
        from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
        from django.contrib.contenttypes.models import ContentType

        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        ungrouped_curator = User.objects.create_user(username='ugcurator13', password='pass')
        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='UG Reviewers 13')
        ct = ContentType.objects.get_for_model(CatalogUngroupedScope)
        GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=scope.pk)
        GroupMembership.objects.create(user=ungrouped_curator, group=group, role=curator_role)

        self.client.force_login(ungrouped_curator)
        response = self.client.get(self.url)
        self.assertTrue(response.context['ungrouped_can_curate'])
        self.assertIn('ungrouped_access', response.context)
        self.assertFalse(response.context['ungrouped_access']['is_admin'])
        self.assertEqual(len(response.context['ungrouped_access']['group_bindings']), 1)


class CatalogDetailViewCardRenderingTest(TestCase):
    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        self.admin_user = User.objects.create_user(username='admin12', password='pass')
        self.catalog = make_catalog('Cat Cards', is_public=True, user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.item = make_catalog_item('CardItem', user=self.admin_user)
        self.catalog.items.add(self.item)
        self.url = reverse('catalog_detail', args=[self.catalog.pk])

    def test_admin_sees_card_grid_markup_and_remove_control(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        self.assertContains(response, 'catalog-card-grid')
        self.assertContains(response, 'catalog-model-card')
        self.assertContains(response, 'remove-item-btn')

    def test_uncurated_item_card_is_not_a_detail_link_for_plain_viewer(self):
        viewer = User.objects.create_user(username='viewer12', password='pass')
        self.client.force_login(viewer)
        response = self.client.get(self.url)
        self.assertNotContains(response, reverse('mycatalog_model_detail', args=[self.item.pk]))

    def test_no_stale_modal_markup_and_group_detach_control_is_admin_only(self):
        """Porting CatalogCurationSectionTemplateTest's intent (c): no leftover
        bespoke 'Manage Collaborators' modal-trigger markup, and a group
        section's admin-only mutating controls (Detach group / Create &
        Attach) render only for an admin, not for a non-admin scoped curator
        viewing the same section read-only."""
        from pipes.catalog.models import CatalogGroup
        from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
        from django.contrib.contenttypes.models import ContentType

        make_role('Curator', 4)
        catalog_group = CatalogGroup.objects.create(catalog=self.catalog, name='Group T', order=1)
        curator_role = AccessRole.objects.get(name='Curator')
        reviewers = AccessGroup.objects.create(name='Group T Reviewers')
        GroupResourceBinding.objects.create(
            group=reviewers, content_type=ContentType.objects.get_for_model(CatalogGroup),
            object_id=catalog_group.pk,
        )
        member = User.objects.create_user(username='groupmember12', password='pass')
        GroupMembership.objects.create(user=member, group=reviewers, role=curator_role)

        self.client.force_login(self.admin_user)
        admin_response = self.client.get(self.url)
        admin_html = admin_response.content.decode()
        self.assertIn('Group T Reviewers', admin_html)
        self.assertIn('Detach group', admin_html)
        self.assertIn('Create &amp; Attach', admin_html)

        self.client.force_login(member)
        member_response = self.client.get(self.url)
        member_html = member_response.content.decode()
        self.assertIn('Group T Reviewers', member_html)
        self.assertNotIn('Detach group', member_html)
        self.assertNotIn('Create &amp; Attach', member_html)

    def test_curated_item_card_links_to_detail_page_for_plain_viewer(self):
        from pipes.catalog.models import CatalogCurationItem
        CatalogCurationItem.objects.filter(catalog=self.catalog, item=self.item).update(
            status=CatalogCurationItem.Status.CURATED
        )
        viewer = User.objects.create_user(username='viewer13', password='pass')
        self.client.force_login(viewer)
        response = self.client.get(self.url)
        self.assertContains(response, reverse('mycatalog_model_detail', args=[self.item.pk]))

    def test_catalog_wide_access_panel_is_inline_not_modal_trigger(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        self.assertNotContains(response, 'catalogAccessModal')
        self.assertContains(response, 'Send curators email notification')


class CatalogDetailViewCardsAndAccessLayoutTest(TestCase):
    """UI follow-up: (1) card grids stretch every card to a uniform row
    height via CSS grid, and (2) each group's/ungrouped section's access
    panel renders as a sub-section of that SAME card (not a separate card
    further down the page)."""

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        make_role('Curator', 4)
        self.admin_user = User.objects.create_user(username='layout_admin', password='pass')
        self.catalog = make_catalog('Cat Layout', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.group = CatalogGroup.objects.create(catalog=self.catalog, name='Layout Group', order=1)
        item = make_catalog_item('layout-item', user=self.admin_user)
        self.catalog.items.add(item)
        self.group.items.add(item)
        self.url = reverse('catalog_detail', args=[self.catalog.pk])

    def test_group_access_panel_renders_inside_the_group_section_not_a_separate_card(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        html = response.content.decode()

        group_section_start = html.index('data-group-id="%d"' % self.group.pk)
        group_section_start = html.rindex('<div class="group-section', 0, group_section_start + 1)
        # The group-section div's matching close is the next top-level sibling
        # boundary — easiest reliable landmark is the add-group row that
        # follows #groups-container, which always comes after every group.
        add_group_row = html.index('id="add-group-row"')
        section_segment = html[group_section_start:add_group_row]

        self.assertIn('curation-section-access-wrap', section_segment)
        self.assertIn('access-group-empty-state', section_segment)

        # And NOT as a separate "<Group Name> — Access" card elsewhere on the page.
        self.assertNotIn('Layout Group — Access', html)

    def test_ungrouped_access_panel_renders_inside_ungrouped_items_card(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        html = response.content.decode()

        # Ungrouped Items now renders AFTER Grouped Items (see
        # test_ungrouped_items_card_renders_after_grouped_items_card), so its
        # card runs from id="catalog-items-card" to the right column's first
        # card (Visibility, for an admin) — a reliable landmark that always
        # follows the left column's last card.
        ungrouped_card_start = html.index('id="catalog-items-card"')
        right_column_start = html.index('col-lg-4', ungrouped_card_start)
        ungrouped_segment = html[ungrouped_card_start:right_column_start]

        self.assertIn('curation-section-access-wrap', ungrouped_segment)
        self.assertNotIn('Ungrouped Items — Access', html)

    def test_ungrouped_items_card_renders_after_grouped_items_card(self):
        """Requirement: Ungrouped Items sits at the bottom, below Grouped
        Items — matching Browse's layout, where named groups come first and
        "Other Items" (the ungrouped equivalent) comes last."""
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        html = response.content.decode()

        groups_card_pos = html.index('id="groups-card"')
        ungrouped_card_pos = html.index('id="catalog-items-card"')
        self.assertLess(groups_card_pos, ungrouped_card_pos)

    def test_add_items_renders_as_last_card_in_grid_not_a_button(self):
        """Requirement: '+ Add Items' is an empty card tile, positioned as
        the last card in the grid, not a separate button below it."""
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        html = response.content.decode()

        group_grid_start = html.index('id="group-items-%d"' % self.group.pk)
        group_grid_end = html.index('</div>', html.index('catalog-add-card', group_grid_start))
        group_grid_segment = html[group_grid_start:group_grid_end]
        self.assertIn('catalog-add-card', group_grid_segment)

        # The add-card is the last element inside the grid: nothing with
        # class="item-row" (a real item card) appears after it.
        add_card_pos = group_grid_segment.index('catalog-add-card')
        self.assertNotIn('item-row', group_grid_segment[add_card_pos:])

    def test_status_badges_render_after_description_with_divider(self):
        """Requirement: curation/publication status moves to the card's
        bottom, below a divider separating it from the description."""
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        html = response.content.decode()

        card_start = html.index('data-item-pk="%d"' % self.group.items.first().pk)
        card_end = html.index('card-overlay-control', card_start)
        card_segment = html[card_start:card_end]

        description_pos = card_segment.find('catalog-card-description')
        divider_pos = card_segment.index('catalog-card-status-divider')
        status_pos = card_segment.index('catalog-card-status-row')
        self.assertLess(divider_pos, status_pos)
        if description_pos != -1:
            self.assertLess(description_pos, divider_pos)

    def test_catalog_card_grid_css_stretches_cards_to_uniform_height(self):
        """Cards of differing content length (e.g. with/without a
        description) must be stretched to a uniform row height by the grid,
        not left to size to their own content."""
        import pipes.catalog as catalog_app
        import os
        css_path = os.path.join(os.path.dirname(catalog_app.__file__), 'static', 'css', 'catalog.css')
        with open(css_path) as f:
            css = f.read()
        grid_rule_start = css.index('.catalog-card-grid {')
        grid_rule_end = css.index('}', grid_rule_start)
        grid_rule = css[grid_rule_start:grid_rule_end]
        self.assertIn('align-items: stretch', grid_rule)
        self.assertIn('grid-auto-rows: 1fr', grid_rule)

        card_rule_start = css.index('.catalog-model-card {')
        card_rule_end = css.index('}', card_rule_start)
        card_rule = css[card_rule_start:card_rule_end]
        self.assertIn('height: 100%', card_rule)


class CatalogDetailViewNoEagerProvisioningTest(TestCase):
    """Porting CatalogCurationViewNoEagerGroupCreationTest: merely viewing the
    merged Manage page must never provision an AccessGroup, GroupResourceBinding,
    or CatalogUngroupedScope row for a section nobody has assigned a curator to."""

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        make_role('Curator', 4)
        self.admin_user = User.objects.create_user(username='admin10', password='pass')
        self.catalog = make_catalog('Cat NoProv', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        CatalogGroup.objects.create(catalog=self.catalog, name='Group X')
        self.url = reverse('catalog_detail', args=[self.catalog.pk])

    def test_viewing_page_creates_no_access_groups_or_bindings_or_scope(self):
        from pipes.access.models import AccessGroup, GroupResourceBinding
        from pipes.catalog.models import CatalogUngroupedScope
        groups_before = set(AccessGroup.objects.values_list('pk', flat=True))
        grb_before = GroupResourceBinding.objects.count()
        scope_before = CatalogUngroupedScope.objects.count()
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(AccessGroup.objects.values_list('pk', flat=True)), groups_before)
        self.assertEqual(GroupResourceBinding.objects.count(), grb_before)
        self.assertEqual(CatalogUngroupedScope.objects.count(), scope_before)


class CatalogDetailViewGroupScopedSectionsTest(TestCase):
    """Porting CatalogGroupScopedCurationTest onto the merged page."""

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        make_role('Curator', 4)
        self.admin_user = User.objects.create_user(username='admin11', password='pass')
        self.group_a_curator = User.objects.create_user(username='curator_a2', password='pass')
        self.catalog_wide_curator = User.objects.create_user(username='curator_wide3', password='pass')
        self.catalog = make_catalog('Cat GS', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        self.group_a = CatalogGroup.objects.create(catalog=self.catalog, name='Group A', order=1)
        self.group_b = CatalogGroup.objects.create(catalog=self.catalog, name='Group B', order=2)
        self.ungrouped_item = make_catalog_item('item-u3', user=self.admin_user)
        self.catalog.items.add(self.ungrouped_item)

        from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding
        from django.contrib.contenttypes.models import ContentType
        curator_role = AccessRole.objects.get(name='Curator')
        group_a_group = AccessGroup.objects.create(name='Group A Reviewers2')
        GroupResourceBinding.objects.create(
            group=group_a_group, content_type=ContentType.objects.get_for_model(CatalogGroup),
            object_id=self.group_a.pk,
        )
        GroupMembership.objects.create(user=self.group_a_curator, group=group_a_group, role=curator_role)
        catalog_wide_group = AccessGroup.objects.create(name='Cat GS Reviewers')
        GroupResourceBinding.objects.create(
            group=catalog_wide_group, content_type=ContentType.objects.get_for_model(Catalog),
            object_id=self.catalog.pk,
        )
        GroupMembership.objects.create(user=self.catalog_wide_curator, group=catalog_wide_group, role=curator_role)
        self.url = reverse('catalog_detail', args=[self.catalog.pk])

    def test_group_scoped_curator_sees_only_group_a(self):
        self.client.force_login(self.group_a_curator)
        response = self.client.get(self.url)
        names = {gd['group'].name for gd in response.context['groups_with_items']}
        self.assertEqual(names, {'Group A'})

    def test_catalog_wide_curator_sees_every_group_and_ungrouped(self):
        self.client.force_login(self.catalog_wide_curator)
        response = self.client.get(self.url)
        names = {gd['group'].name for gd in response.context['groups_with_items']}
        self.assertEqual(names, {'Group A', 'Group B'})
        self.assertIn(self.ungrouped_item, response.context['ungrouped_items'])

    def test_admin_sees_every_group_each_with_own_access_panel(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        sections = {gd['group'].name: gd for gd in response.context['groups_with_items']}
        self.assertEqual(set(sections), {'Group A', 'Group B'})
        own_group_names = {gb.group.name for gb in sections['Group A']['access']['group_bindings']}
        self.assertIn('Group A Reviewers2', own_group_names)
        self.assertEqual(list(sections['Group B']['access']['group_bindings']), [])


class CatalogDetailViewNoNestedFormTest(TestCase):
    """Critical #1 regression: catalog-edit-form must never contain a nested
    <form> — HTML parsers (and real browsers) drop a nested form's own open
    tag and treat its first </form> as closing the OUTER form early, which
    silently strips catalog-edit-form's own fields (group_ids, group_names,
    group_<pk>_items, ...) from its submitted FormData on the very next
    autosave, and CatalogUpdateView.post() then deletes every CatalogGroup
    in the catalog (ADR: see the final-review report). The access panels
    (partials/curation-section-access.html, which itself renders several
    <form hx-post> elements) must render as siblings AFTER catalog-edit-
    form's closing </form>, never as descendants of it.

    This check only catches the bug by locating byte offsets in the raw
    rendered HTML — Django's test client / response.context checks alone
    would never have caught it, since the view's context was already
    correct; only the template's nesting was broken.
    """

    def setUp(self):
        self.admin_role = make_role('Admin', 5)
        make_role('Curator', 4)
        self.admin_user = User.objects.create_user(username='admin_nf', password='pass')
        self.catalog = make_catalog('Cat NoNestedForm', user=self.admin_user)
        bind_user_as_admin(self.admin_user, self.catalog)
        # An access panel renders for a group/ungrouped section only when an
        # access group is actually attached there (collaborators_context
        # always returns a dict, but the panel's forms render regardless of
        # group_bindings — the create/attach controls alone are <form>s) —
        # a CatalogGroup is enough to exercise the Grouped Items section's
        # access panel, and every catalog always has (at minimum) a reachable
        # Ungrouped Items access panel for the admin.
        self.group = CatalogGroup.objects.create(catalog=self.catalog, name='Group NF', order=1)
        item = make_catalog_item('nf-item', user=self.admin_user)
        self.catalog.items.add(item)
        self.group.items.add(item)
        self.url = reverse('catalog_detail', args=[self.catalog.pk])

    def _no_nested_form(self, html):
        start = html.index('id="catalog-edit-form"')
        open_tag_start = html.rfind('<form', 0, start)
        self.assertNotEqual(open_tag_start, -1, 'could not locate catalog-edit-form open tag')
        close_tag = html.index('</form>', open_tag_start)
        segment = html[open_tag_start:close_tag]
        # segment includes catalog-edit-form's own <form ...> opening tag
        # itself, so exactly one '<form' substring (its own) is expected.
        self.assertEqual(
            segment.count('<form'), 1,
            'catalog-edit-form contains a nested <form> — browsers will '
            'silently close catalog-edit-form early at the nested form\'s '
            '</form>, dropping group_ids/group_names/group_<pk>_items from '
            'the next autosave.',
        )

    def test_admin_page_has_no_nested_form_inside_catalog_edit_form(self):
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        html = response.content.decode()
        self.assertIn('id="catalog-edit-form"', html)
        self._no_nested_form(html)

    def test_access_panels_render_as_forms_outside_catalog_edit_form(self):
        """Confirms the access panels actually render <form hx-post> markup
        on this page (so the no-nested-form check above isn't vacuously
        passing because the panels never rendered at all)."""
        self.client.force_login(self.admin_user)
        response = self.client.get(self.url)
        html = response.content.decode()
        start = html.index('id="catalog-edit-form"')
        close_tag = html.index('</form>', html.rfind('<form', 0, start))
        after_form = html[close_tag + len('</form>'):]
        self.assertIn('hx-post', after_form)
        self.assertIn('Create New Group', after_form)
        self.assertIn('Attach Existing Group', after_form)
