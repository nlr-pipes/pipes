"""Visibility and permission matrix (ADR 0029 §7-§8)."""
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase

from pipes.catalog.helpers.visibility import (
    archived_items, bound_catalog_ids, can_see_pending, catalog_chips, catalog_chips_by_entity,
    is_catalog_admin,
    live_items, status_visible_items, user_can_curate_item, user_can_edit_master,
    user_can_see_master, visible_masters,
)
from pipes.catalog.models import CatalogUngroupedScope
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_group, make_master, make_roles, make_user,
)

META = {'name': 'm'}



class VisibilityMatrix(TestCase):
    def setUp(self):
        make_roles()
        self.anon = AnonymousUser()
        self.unbound = make_user('unbound')
        self.viewer = make_user('viewer')
        self.group_curator = make_user('gcur')
        self.admin = make_user('admin')
        self.owner = make_user('owner')
        self.root = make_user('root', superuser=True)

        self.P = make_catalog('P', is_public=True, admin=self.admin)
        self.Q = make_catalog('Q', is_public=False, admin=self.admin)
        self.G1 = make_group(self.Q, 'G1')
        self.G2 = make_group(self.Q, 'G2', order=1)
        CatalogUngroupedScope.objects.create(catalog=self.Q)
        bind(self.viewer, self.Q, 'Viewer')
        bind(self.group_curator, self.G1, 'Curator')

        def m(name):
            return make_master(name, owner=self.owner)
        self.e_pub, self.e_live, self.e_pend, self.e_arch, self.e_pend_p = (
            m('pub'), m('live'), m('pend'), m('arch'), m('pendp'))
        # P: live+approved, live-only, pending-only (public catalog), archived
        self.p_pub = make_catalog_item(self.P, self.e_pub, 'version_curated',
                                       live=META, approved_public=True)
        self.p_live = make_catalog_item(self.P, self.e_live, 'version_curated', live=META)
        self.p_pend = make_catalog_item(self.P, self.e_pend_p, 'curation_required', pending=META)
        self.p_arch = make_catalog_item(self.P, self.e_arch, 'version_curated', live=META,
                                        approved_public=True, archived=True)
        # Q: live, pending-only (group G1), pending-only ungrouped, live+pending in G2
        self.q_live = make_catalog_item(self.Q, self.e_live, 'version_curated', live=META)
        self.q_pend_g1 = make_catalog_item(self.Q, self.e_pend, 'in_curation',
                                           pending=META, group=self.G1)
        self.q_pend_ung = make_catalog_item(self.Q, self.e_pub, 'curation_required', pending=META)
        self.q_both_g2 = make_catalog_item(self.Q, self.e_arch, 'in_curation',
                                           live=META, pending={'name': 'new'}, group=self.G2)

    def ids(self, qs):
        return set(qs.values_list('pk', flat=True))

    def test_anonymous_sees_only_public_catalog_live_approved_items(self):
        self.assertEqual(self.ids(live_items(self.anon)), {self.p_pub.pk})
        self.assertEqual(self.ids(status_visible_items(self.anon)), {self.p_pub.pk})

    def test_logged_in_unbound_sees_live_in_public_catalog_only(self):
        self.assertEqual(self.ids(live_items(self.unbound)), {self.p_pub.pk, self.p_live.pk})

    def test_bound_viewer_sees_status_only_rows_but_not_in_live_items(self):
        live = self.ids(live_items(self.viewer))
        self.assertEqual(live, {self.p_pub.pk, self.p_live.pk, self.q_live.pk, self.q_both_g2.pk})
        status = self.ids(status_visible_items(self.viewer))
        self.assertTrue({self.q_pend_g1.pk, self.q_pend_ung.pk} <= status)
        self.assertFalse({self.q_pend_g1.pk, self.q_pend_ung.pk} & live)
        self.assertNotIn(self.p_pend.pk, status)  # viewer is bound to Q only, not P

    def test_public_catalog_membership_alone_never_reveals_status_only_rows(self):
        for user in (self.anon, self.unbound):
            self.assertNotIn(self.p_pend.pk, self.ids(status_visible_items(user)))
        self.assertNotIn(self.q_pend_g1.pk, self.ids(status_visible_items(self.unbound)))

    def test_archived_excluded_everywhere_except_archived_items(self):
        for user in (self.anon, self.unbound, self.viewer, self.admin, self.root):
            self.assertNotIn(self.p_arch.pk, self.ids(live_items(user)))
            self.assertNotIn(self.p_arch.pk, self.ids(status_visible_items(user)))
        self.assertEqual(self.ids(archived_items(self.admin, self.P)), {self.p_arch.pk})
        self.assertEqual(self.ids(archived_items(self.root, self.P)), {self.p_arch.pk})
        for user in (self.anon, self.unbound, self.viewer):
            self.assertEqual(self.ids(archived_items(user, self.P)), set())

    def test_can_see_pending_true_for_scope_curator_and_catalog_admin_false_for_viewer_and_owner(self):
        self.assertTrue(can_see_pending(self.group_curator, self.q_pend_g1))
        self.assertTrue(can_see_pending(self.admin, self.q_pend_g1))
        self.assertTrue(can_see_pending(self.root, self.q_pend_g1))
        self.assertFalse(can_see_pending(self.viewer, self.q_pend_g1))
        self.assertFalse(can_see_pending(self.owner, self.q_pend_g1))
        self.assertFalse(can_see_pending(self.unbound, self.q_pend_g1))
        self.assertFalse(can_see_pending(self.anon, self.q_pend_g1))

    def test_group_curator_cannot_curate_ungrouped_or_other_group_item(self):
        self.assertTrue(user_can_curate_item(self.group_curator, self.q_pend_g1))
        self.assertFalse(user_can_curate_item(self.group_curator, self.q_pend_ung))
        self.assertFalse(user_can_curate_item(self.group_curator, self.q_both_g2))
        self.assertFalse(can_see_pending(self.group_curator, self.q_both_g2))
        # catalog-wide curator curates everything in the catalog
        wide = make_user('wide')
        bind(wide, self.Q, 'Curator')
        for it in (self.q_pend_g1, self.q_pend_ung, self.q_both_g2):
            self.assertTrue(user_can_curate_item(wide, it))
        self.assertFalse(user_can_curate_item(wide, self.p_pend))

    def test_catalog_admin_curates_every_item(self):
        self.assertTrue(is_catalog_admin(self.admin, self.Q))
        self.assertTrue(user_can_curate_item(self.admin, self.q_pend_g1))
        self.assertFalse(is_catalog_admin(self.group_curator, self.Q))

    def test_master_content_visible_only_to_entity_bound(self):
        self.assertTrue(user_can_see_master(self.owner, self.e_pub))
        self.assertTrue(user_can_see_master(self.root, self.e_pub))
        for user in (self.unbound, self.viewer, self.admin, self.group_curator, self.anon):
            self.assertFalse(user_can_see_master(user, self.e_pub))
        grp_user = make_user('grpuser')
        bind(grp_user, self.e_pub, 'Viewer')
        self.assertTrue(user_can_see_master(grp_user, self.e_pub))

    def test_edit_master_requires_editor_and_active(self):
        viewer = make_user('mviewer')
        editor = make_user('meditor')
        bind(viewer, self.e_pub, 'Viewer')
        bind(editor, self.e_pub, 'Editor')
        self.assertFalse(user_can_edit_master(viewer, self.e_pub))
        self.assertTrue(user_can_edit_master(editor, self.e_pub))
        self.assertTrue(user_can_edit_master(self.owner, self.e_pub))
        self.assertTrue(user_can_edit_master(self.root, self.e_pub))
        self.assertFalse(user_can_edit_master(self.unbound, self.e_pub))
        self.e_pub.is_active = False
        self.e_pub.save()
        for user in (editor, self.owner, self.root):
            self.assertFalse(user_can_edit_master(user, self.e_pub))

    def test_visible_masters_includes_unbound_via_visible_copy(self):
        got = self.ids(visible_masters(self.unbound, 'catalog_model'))
        self.assertEqual(got, {self.e_pub.pk, self.e_live.pk})  # via live copies in P
        self.assertNotIn(self.e_pend.pk, got)
        owner_got = self.ids(visible_masters(self.owner, 'catalog_model'))
        self.assertEqual(owner_got, {self.e_pub.pk, self.e_live.pk, self.e_pend.pk,
                                     self.e_arch.pk, self.e_pend_p.pk})
        self.assertEqual(self.ids(visible_masters(self.anon, 'catalog_model')), {self.e_pub.pk})
        self.assertEqual(visible_masters(self.owner, 'catalog_dataset').count(), 0)
        self.assertEqual(visible_masters(self.root, 'catalog_model').count(), 5)
        self.e_pend.is_active = False
        self.e_pend.save()
        self.assertNotIn(self.e_pend.pk, self.ids(visible_masters(self.owner, 'catalog_model')))

    def test_catalog_chips_hides_catalogs_user_cannot_see(self):
        names = [c['catalog_name'] for c in catalog_chips(self.e_live, self.unbound)]
        self.assertEqual(names, ['P'])
        names = [c['catalog_name'] for c in catalog_chips(self.e_live, self.viewer)]
        self.assertEqual(names, ['P', 'Q'])
        self.assertEqual(catalog_chips(self.e_pend, self.unbound), [])
        chip = catalog_chips(self.e_arch, self.viewer)[0]
        self.assertEqual(chip['catalog_name'], 'Q')
        self.assertTrue(chip['has_pending_update'])
        # The chip shows the curated version's status; the update is the marker.
        self.assertEqual(chip['status_label'], 'Version Curated')
        self.assertEqual(set(chip), {'item_id', 'catalog_id', 'catalog_name', 'status',
                                     'status_label', 'approved_public', 'archived',
                                     'has_pending_update', 'version_name', 'updated_at'})

    def test_catalog_chips_by_entity_equals_catalog_chips_per_entity(self):
        entities = [self.e_pub, self.e_live, self.e_pend, self.e_arch, self.e_pend_p]
        for user in (self.anon, self.unbound, self.viewer, self.group_curator,
                     self.admin, self.root):
            batched = catalog_chips_by_entity(entities, user)
            for entity in entities:
                self.assertEqual(
                    batched.get(entity.pk, []), catalog_chips(entity, user),
                    f'{user} / {entity.name}')

    def test_catalog_chips_by_entity_uses_constant_queries(self):
        entities = [self.e_pub, self.e_live, self.e_pend, self.e_arch, self.e_pend_p]
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as one:
            catalog_chips_by_entity(entities[:1], self.viewer)
        with CaptureQueriesContext(connection) as many:
            catalog_chips_by_entity(entities, self.viewer)
        self.assertEqual(len(one), len(many))

    def test_bound_catalog_ids_excludes_public_only_access(self):
        self.assertEqual(bound_catalog_ids(self.unbound), set())
        self.assertEqual(bound_catalog_ids(self.anon), set())
        self.assertEqual(bound_catalog_ids(self.viewer), {self.Q.pk})
        self.assertEqual(bound_catalog_ids(self.group_curator), {self.Q.pk})
        self.assertEqual(bound_catalog_ids(self.admin), {self.P.pk, self.Q.pk})
