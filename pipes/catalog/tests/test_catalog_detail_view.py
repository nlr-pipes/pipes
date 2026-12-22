"""Catalog Manage page (`/catalogs/<pk>/`, CatalogDetailView) on per-catalog
CatalogItem rows (ADR 0029 §8, §9).

There is no browser in the test environment (Ruling P5), so the template-render
tests below cover what a manual browser check would: the overview links, the
filters, the add picker form, the remove modals
and the archive/restore controls."""

from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessGroup, GroupResourceBinding
from pipes.catalog.models import CatalogItem, CatalogItemStatus, CatalogUngroupedScope
from pipes.catalog.tests.factories import (
    bind, default_metadata, make_catalog, make_catalog_item, make_group, make_master,
    make_roles, make_user,
)

S = CatalogItemStatus


def meta(name, description='desc', kind='catalog_model'):
    m = default_metadata(name, kind)
    m['description'] = description
    return m


def card_pks(response):
    """CatalogItem pks rendered as cards in the section grids (not Archived)."""
    pks = set()
    for gd in response.context['groups_with_items']:
        if gd['displayed']:
            pks.update(i.pk for i in gd['items'])
    if response.context['ungrouped_displayed']:
        pks.update(i.pk for i in response.context['ungrouped_items'])
    return pks


class ManageBase(TestCase):
    def setUp(self):
        make_roles()
        self.admin = make_user('admin')
        self.catalog = make_catalog('Cat', is_public=True, admin=self.admin)
        self.url = reverse('catalog_detail', args=[self.catalog.pk])

    def get(self, user, **params):
        self.client.force_login(user)
        return self.client.get(self.url, params)

    def item(self, name, status=S.UNCURATED, group=None, live=None, pending=None,
             approved_public=False, archived=False, kind='catalog_model'):
        master = make_master(name, kind=kind, owner=self.admin)
        return make_catalog_item(
            self.catalog, master, status=status, group=group, live=live, pending=pending,
            approved_public=approved_public, archived=archived)


class AccessAndTierTests(ManageBase):
    def test_login_required(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_admin_can_access(self):
        r = self.get(self.admin)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.context['is_admin'])
        self.assertTrue(r.context['is_curator'])

    def test_private_catalog_404_for_unrelated_user(self):
        private = make_catalog('Priv', admin=self.admin)
        self.client.force_login(make_user('stranger'))
        r = self.client.get(reverse('catalog_detail', args=[private.pk]))
        self.assertEqual(r.status_code, 404)

    def test_public_catalog_plain_viewer_gets_read_only_page(self):
        r = self.get(make_user('viewer'))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.context['is_admin'])
        self.assertFalse(r.context['is_curator'])
        self.assertTrue(r.context['is_viewer_only'])

    def test_catalog_wide_curator_is_curator_not_admin(self):
        curator = make_user('curator')
        bind(curator, self.catalog, 'Curator')
        r = self.get(curator)
        self.assertTrue(r.context['is_curator'])
        self.assertFalse(r.context['is_admin'])

    def test_collaborator_context_for_admin(self):
        r = self.get(self.admin)
        self.assertIn('collab_create_url', r.context)
        self.assertEqual(list(r.context['user_groups']), [])

    def test_group_binding_carries_members_and_roles(self):
        bind(self.admin, self.catalog, 'Admin')
        r = self.get(self.admin)
        binding = r.context['group_bindings'][0]
        self.assertEqual(len(binding.members), 1)
        self.assertTrue(hasattr(binding.members[0], 'remove_url'))

    def test_scoped_curator_sees_only_own_sections(self):
        group_a = make_group(self.catalog, 'Group A', order=1)
        group_b = make_group(self.catalog, 'Group B', order=2)
        a = self.item('a-master', group=group_a, pending=meta('a-pending-name'))
        self.item('b-master', status=S.PUBLISHED, group=group_b, live=meta('b-live-name'))
        self.item('u-master', status=S.PUBLISHED, live=meta('u-live-name'))
        curator = make_user('curator_a')
        bind(curator, group_a, 'Curator')

        r = self.get(curator)
        self.assertEqual(r.status_code, 200)
        sections = r.context['groups_with_items']
        self.assertEqual([gd['group'].name for gd in sections], ['Group A'])
        self.assertTrue(sections[0]['can_curate'])
        self.assertFalse(sections[0]['access']['is_admin'])
        self.assertEqual([i.pk for i in sections[0]['items']], [a.pk])
        self.assertFalse(r.context['ungrouped_displayed'])
        self.assertEqual(r.context['ungrouped_items'], [])
        self.assertContains(r, 'a-pending-name')
        self.assertNotContains(r, 'b-live-name')
        self.assertNotContains(r, 'u-live-name')
        self.assertNotContains(r, 'b-master')
        self.assertNotContains(r, 'u-master')

    def test_catalog_wide_curator_sees_every_group_and_ungrouped(self):
        make_group(self.catalog, 'Group A', order=1)
        make_group(self.catalog, 'Group B', order=2)
        u = self.item('u-item')
        curator = make_user('curator_wide')
        bind(curator, self.catalog, 'Curator')
        r = self.get(curator)
        self.assertEqual({gd['group'].name for gd in r.context['groups_with_items']},
                         {'Group A', 'Group B'})
        self.assertIn(u, r.context['ungrouped_items'])

    def test_admin_sees_every_group_each_with_own_access_panel(self):
        group_a = make_group(self.catalog, 'Group A', order=1)
        make_group(self.catalog, 'Group B', order=2)
        reviewer = make_user('reviewer')
        membership = bind(reviewer, group_a, 'Curator')
        r = self.get(self.admin)
        sections = {gd['group'].name: gd for gd in r.context['groups_with_items']}
        self.assertEqual(set(sections), {'Group A', 'Group B'})
        self.assertIn(membership.group.name,
                      {gb.group.name for gb in sections['Group A']['access']['group_bindings']})
        self.assertEqual(list(sections['Group B']['access']['group_bindings']), [])

    def test_admin_sees_empty_ungrouped_access_when_no_scope_row(self):
        self.assertFalse(CatalogUngroupedScope.objects.filter(catalog=self.catalog).exists())
        r = self.get(self.admin)
        self.assertEqual(r.context['ungrouped_access']['group_bindings'], [])
        self.assertTrue(r.context['ungrouped_access']['is_admin'])
        self.assertContains(r, 'No access group attached')
        self.assertContains(r, 'Create &amp; Attach')

    def test_ungrouped_curator_sees_ungrouped_section_read_only(self):
        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        curator = make_user('ug_curator')
        bind(curator, scope, 'Curator')
        r = self.get(curator)
        self.assertTrue(r.context['ungrouped_can_curate'])
        self.assertFalse(r.context['ungrouped_access']['is_admin'])
        self.assertEqual(len(r.context['ungrouped_access']['group_bindings']), 1)

    def test_group_detach_control_is_admin_only(self):
        group = make_group(self.catalog, 'Group T')
        member = make_user('member')
        membership = bind(member, group, 'Curator')
        admin_html = self.get(self.admin).content.decode()
        self.assertIn(membership.group.name, admin_html)
        self.assertIn('Detach group', admin_html)
        member_html = self.get(member).content.decode()
        self.assertIn(membership.group.name, member_html)
        self.assertNotIn('Detach group', member_html)
        self.assertNotIn('Create &amp; Attach', member_html)
        self.assertNotIn('catalogAccessModal', admin_html)
        self.assertIn('Send curation reminder email', admin_html)

    def test_viewing_page_provisions_nothing(self):
        make_group(self.catalog, 'Group X')
        groups_before = AccessGroup.objects.count()
        grb_before = GroupResourceBinding.objects.count()
        self.assertEqual(self.get(self.admin).status_code, 200)
        self.assertEqual(AccessGroup.objects.count(), groups_before)
        self.assertEqual(GroupResourceBinding.objects.count(), grb_before)
        self.assertFalse(CatalogUngroupedScope.objects.filter(catalog=self.catalog).exists())


class OverviewTests(ManageBase):
    def setUp(self):
        super().setUp()
        self.required = self.item('required-item')
        self.in_curation = self.item('in-curation-item', status=S.IN_CURATION)
        self.public = self.item('public-item', status=S.PUBLISHED, approved_public=True)
        self.curated = self.item('curated-item', status=S.PUBLISHED)
        # Live copy plus a pending update copied from the current master.
        master = make_master('updating-item', owner=self.admin)
        self.updating = make_catalog_item(
            self.catalog, master, status=S.IN_CURATION, live=meta('updating-live'),
            pending=master.current_version.metadata)
        self.archived = self.item('archived-item', status=S.PUBLISHED, archived=True)

    def test_header_total_counts_the_viewers_items_and_archived_separately(self):
        ctx = self.get(self.admin).context
        self.assertEqual((ctx['total_items'], ctx['archived_total']), (5, 1))
        html = self.get(self.admin).content.decode()
        self.assertIn('catalog-browse-head-name', html)
        self.assertIn('5 items', html)
        self.assertIn('1 archived', html)

    def test_overview_counts_match_viewer_visibility(self):
        self.assertEqual(self.get(self.admin).context['overview'], {
            'uncurated': 1, 'in_curation': 2, 'published': 3,
            'approved_public': 1, 'archived': 1, 'master_changed': 0,
        })
        # Public-catalog access alone: live copies only.
        self.assertEqual(self.get(make_user('viewer')).context['overview'], {
            'uncurated': 0, 'in_curation': 1, 'published': 3,
            'approved_public': 1, 'archived': 0, 'master_changed': 0,
        })
        # RBAC-bound viewer: also the in-progress rows, status only; no archived.
        bound = make_user('bound')
        bind(bound, self.catalog, 'Viewer')
        self.assertEqual(self.get(bound).context['overview'], {
            'uncurated': 1, 'in_curation': 2, 'published': 3,
            'approved_public': 1, 'archived': 0, 'master_changed': 0,
        })
        # Scoped curator: only their own section, archived included; the
        # ungrouped rows above (archived one too) are not counted.
        group = make_group(self.catalog, 'G')
        master = make_master('g-in-curation', owner=self.admin)
        make_catalog_item(self.catalog, master, status=S.IN_CURATION, group=group)
        master = make_master('g-archived', owner=self.admin)
        make_catalog_item(self.catalog, master, status=S.PUBLISHED, group=group,
                          archived=True)
        curator = make_user('g_curator')
        bind(curator, group, 'Curator')
        self.assertEqual(self.get(curator).context['overview'], {
            'uncurated': 0, 'in_curation': 1, 'published': 0,
            'approved_public': 0, 'archived': 1, 'master_changed': 0,
        })

    def test_stage_filter_limits_cards(self):
        r = self.get(self.admin, stage='in_curation')
        self.assertEqual(r.context['status_filter'], 'in_curation')
        self.assertEqual(card_pks(r), {self.in_curation.pk, self.updating.pk})
        self.assertNotContains(r, 'required-item')
        self.assertNotContains(r, 'curated-item')
        # Counts stay unfiltered so the other stages remain clickable.
        self.assertEqual(r.context['overview']['published'], 3)

        r = self.get(self.admin, stage='approved_public')
        self.assertEqual(card_pks(r), {self.public.pk})

        r = self.get(self.admin, stage='archived')
        self.assertEqual(card_pks(r), set())
        self.assertEqual([i.pk for i in r.context['archived']], [self.archived.pk])

        r = self.get(self.admin, stage='bogus')
        self.assertIsNone(r.context['status_filter'])
        self.assertEqual(card_pks(r), {self.required.pk, self.in_curation.pk, self.public.pk,
                                       self.curated.pk, self.updating.pk})

    def test_pending_update_marker(self):
        r = self.get(self.admin)
        cards = {i.pk: i for i in r.context['ungrouped_items']}
        self.assertEqual(cards[self.updating.pk].pending_update_status, S.IN_CURATION)
        self.assertIsNone(cards[self.in_curation.pk].pending_update_status)
        self.assertIsNone(cards[self.curated.pk].pending_update_status)
        self.assertContains(r, 'Pending update · In Curation', count=1)


class SectionFilterTests(ManageBase):
    def setUp(self):
        super().setUp()
        self.group_a = make_group(self.catalog, 'Group A', order=1)
        self.group_b = make_group(self.catalog, 'Group B', order=2)
        self.in_a = self.item('in-a', group=self.group_a)
        self.in_b = self.item('in-b', group=self.group_b)
        self.ungrouped = self.item('ungrouped-one')

    def test_section_filter_limits_sections(self):
        r = self.get(self.admin, section=str(self.group_a.pk))
        self.assertEqual(r.context['section_filter'], str(self.group_a.pk))
        self.assertEqual(card_pks(r), {self.in_a.pk})
        r = self.get(self.admin, section='ungrouped')
        self.assertEqual(card_pks(r), {self.ungrouped.pk})
        r = self.get(self.admin, section='all')
        self.assertEqual(card_pks(r), {self.in_a.pk, self.in_b.pk, self.ungrouped.pk})
        r = self.get(self.admin, section='999999')
        self.assertIsNone(r.context['section_filter'])
        self.assertEqual(card_pks(r), {self.in_a.pk, self.in_b.pk, self.ungrouped.pk})

    def test_hidden_section_keeps_its_group_inputs_for_autosave(self):
        """CatalogUpdateView deletes every group missing from `group_ids`, so a
        section hidden by the filter must still post its id and name."""
        html = self.get(self.admin, section='ungrouped').content.decode()
        for group in (self.group_a, self.group_b):
            self.assertIn(
                f'<input type="hidden" name="group_ids" value="{group.pk}" form="catalog-edit-form">',
                html)
            self.assertIn(
                f'<input type="hidden" name="group_names" value="{group.name}" form="catalog-edit-form">',
                html)


class PendingSafetyTests(ManageBase):
    def setUp(self):
        super().setUp()
        self.live_with_pending = self.item(
            'live-master', status=S.IN_CURATION, live=meta('live-name', 'LIVE-DESC'),
            pending=meta('pending-secret-name', 'PENDING-SECRET-DESC'))
        self.status_only = self.item(
            'status-only-master', status=S.IN_CURATION,
            pending=meta('status-only-secret-name', 'STATUS-ONLY-SECRET-DESC'))

    def assert_no_pending(self, response):
        for secret in ('pending-secret-name', 'PENDING-SECRET-DESC',
                       'status-only-secret-name', 'STATUS-ONLY-SECRET-DESC'):
            self.assertNotContains(response, secret)

    def test_plain_viewer_never_sees_pending_values(self):
        viewer = self.get(make_user('viewer'))
        self.assert_no_pending(viewer)
        self.assertContains(viewer, 'LIVE-DESC')
        self.assertNotContains(viewer, 'status-only-master')

        bound_user = make_user('bound')
        bind(bound_user, self.catalog, 'Viewer')
        bound = self.get(bound_user)
        self.assert_no_pending(bound)
        self.assertContains(bound, 'LIVE-DESC')
        # Status-only row: the entity name and stage, no metadata.
        self.assertContains(bound, 'status-only-master')
        self.assertIn(self.status_only.pk, card_pks(bound))

    def test_curator_of_other_section_never_sees_pending_values(self):
        group = make_group(self.catalog, 'Other')
        curator = make_user('other_curator')
        bind(curator, group, 'Curator')
        self.assert_no_pending(self.get(curator))

    def test_admin_sees_pending_values_of_status_only_rows(self):
        r = self.get(self.admin)
        self.assertContains(r, 'status-only-secret-name')
        self.assertContains(r, 'LIVE-DESC')


class ArchivedSectionTests(ManageBase):
    def setUp(self):
        super().setUp()
        self.archived = self.item('archived-master', status=S.PUBLISHED, archived=True)
        self.restore_url = reverse('catalog_item_restore', args=[self.catalog.pk, self.archived.pk])

    def test_admin_sees_archived_section(self):
        r = self.get(self.admin)
        self.assertEqual([i.pk for i in r.context['archived']], [self.archived.pk])
        self.assertNotIn(self.archived.pk, card_pks(r))
        self.assertContains(r, 'id="archived-items-card"')
        self.assertContains(r, f'action="{self.restore_url}"')
        self.assertContains(r, reverse('mycatalog_model_detail', args=[self.archived.pk]))

    def test_curator_sees_archived_section_without_restore(self):
        curator = make_user('curator')
        bind(curator, self.catalog, 'Curator')
        r = self.get(curator)
        self.assertContains(r, 'id="archived-items-card"')
        self.assertContains(r, 'archived-master')
        self.assertNotContains(r, self.restore_url)

    def test_viewer_does_not_see_archived_section(self):
        bound = make_user('bound')
        bind(bound, self.catalog, 'Viewer')
        for user in (bound, make_user('viewer')):
            r = self.get(user)
            self.assertEqual(r.context['archived'], [])
            self.assertNotContains(r, 'id="archived-items-card"')
            self.assertNotContains(r, 'archived-master')

    def test_scoped_curator_sees_only_own_sections_archived_items(self):
        """archived_items() returns every archived row to any curator of the
        catalog; the page keeps only rows in the viewer's own sections."""
        group = make_group(self.catalog, 'G')
        in_group = self.item('archived-in-group-master', group=group, archived=True,
                             pending=meta('archived-pending-secret'))
        scope = CatalogUngroupedScope.objects.create(catalog=self.catalog)
        ug_curator = make_user('ug_curator')
        bind(ug_curator, scope, 'Curator')
        r = self.get(ug_curator)
        self.assertEqual([i.pk for i in r.context['archived']], [self.archived.pk])
        self.assertEqual(r.context['overview']['archived'], 1)
        self.assertNotContains(r, 'archived-in-group-master')
        self.assertNotContains(r, 'archived-pending-secret')

        group_curator = make_user('g_curator')
        bind(group_curator, group, 'Curator')
        r = self.get(group_curator)
        self.assertEqual([i.pk for i in r.context['archived']], [in_group.pk])
        self.assertNotContains(r, '>archived-master<')
        self.assertNotIn(self.archived.pk, [i.pk for i in r.context['archived']])
        # Within their own section the curator sees the pending copy.
        self.assertContains(r, 'archived-pending-secret')

        admin = self.get(self.admin)
        self.assertEqual({i.pk for i in admin.context['archived']}, {self.archived.pk, in_group.pk})
        self.assertContains(admin, 'archived-pending-secret')


class MasterChangedTests(ManageBase):
    def test_master_changed_count_and_card_marker(self):
        item = self.item('changing', status=S.PUBLISHED)
        self.item('steady', status=S.PUBLISHED)
        version = item.entity.current_version
        version.metadata = {**version.metadata, 'description': 'edited on the master'}
        version.save()

        r = self.get(self.admin)
        self.assertEqual(r.context['overview']['master_changed'], 1)
        cards = {i.pk: i for i in r.context['ungrouped_items']}
        self.assertTrue(cards[item.pk].master_changed)
        self.assertContains(r, 'Master changed', count=1)
        self.assertContains(r, '1 item has master changes waiting')
        self.assertContains(r, 'href="?stage=master_changed"')
        self.assertEqual(card_pks(self.get(self.admin, stage='master_changed')), {item.pk})

        # Plain viewers get no master-changed count or marker (it is curator work).
        viewer = self.get(make_user('viewer'))
        self.assertEqual(viewer.context['overview']['master_changed'], 0)
        self.assertNotContains(viewer, 'Master changed')
        self.assertNotContains(viewer, 'master changes waiting')

    def test_retired_master_not_counted_and_badged(self):
        item = self.item('retired', status=S.PUBLISHED)
        version = item.entity.current_version
        version.metadata = {**version.metadata, 'description': 'edited'}
        version.save()
        item.entity.is_active = False
        item.entity.save()
        r = self.get(self.admin)
        self.assertEqual(r.context['overview']['master_changed'], 0)
        self.assertContains(r, 'Master retired')


class PickerTests(ManageBase):
    def test_picker_lists_only_masters_admin_can_see_and_not_already_added(self):
        addable = make_master('addable-master', owner=self.admin)
        addable_dataset = make_master('addable-dataset', kind='catalog_dataset', owner=self.admin)
        in_catalog = self.item('already-in-master')
        archived_here = self.item('archived-here-master', archived=True)
        retired = make_master('retired-master', owner=self.admin)
        retired.is_active = False
        retired.save()
        # Visible to the admin only through a live copy elsewhere: no Entity binding.
        stranger = make_user('stranger')
        elsewhere = make_catalog('Elsewhere', is_public=True, admin=stranger)
        unseen = make_master('copy-only-master', owner=stranger)
        make_catalog_item(elsewhere, unseen, status=S.PUBLISHED)

        r = self.get(self.admin)
        self.assertEqual({e.pk for e in r.context['add_picker_masters']},
                         {addable.pk, addable_dataset.pk})
        add_url = reverse('catalog_item_add', args=[self.catalog.pk])
        self.assertContains(r, f'action="{add_url}"')
        self.assertContains(r, f'name="entity_ids" value="{addable.pk}"')
        self.assertContains(r, f'name="entity_ids" value="{addable_dataset.pk}"')
        for e in (in_catalog.entity, archived_here.entity, retired, unseen):
            self.assertNotContains(r, f'name="entity_ids" value="{e.pk}"')
        self.assertNotContains(r, 'copy-only-master')
        self.assertContains(r, 'name="group_id"')
        self.assertNotContains(r, 'ALL_ITEMS')

    def test_picker_lists_each_masters_contacts(self):
        with_author = make_master('has-contact', owner=self.admin,
                                  metadata={'name': 'has-contact', 'authors': [{'email': 'a@example.org'}]})
        without = make_master('no-contact', owner=self.admin, metadata={'name': 'no-contact'})
        r = self.get(self.admin)
        contacts = {e.pk: e.contacts for e in r.context['add_picker_masters']}
        self.assertEqual(contacts[with_author.pk], ['a@example.org'])
        self.assertEqual(contacts[without.pk], [])
        self.assertContains(r, 'a@example.org')
        self.assertContains(r, 'No contact email')

    def test_non_admin_gets_no_picker(self):
        make_master('addable-master', owner=self.admin)
        curator = make_user('curator')
        bind(curator, self.catalog, 'Curator')
        r = self.get(curator)
        self.assertEqual(list(r.context.get('add_picker_masters', [])), [])
        self.assertNotContains(r, reverse('catalog_item_add', args=[self.catalog.pk]))
        self.assertNotContains(r, 'item-picker-panel')


class FormIntegrityTests(ManageBase):
    """catalog-edit-form must never contain a nested <form> (browsers close the
    outer form early and drop group_ids from the next autosave, which deletes
    every group). The access panels, the picker, the remove modals and the
    restore forms all render outside it."""

    def setUp(self):
        super().setUp()
        self.group = make_group(self.catalog, 'Group NF', order=1)
        self.item('nf-item', group=self.group)
        self.item('nf-archived', archived=True, status=S.PUBLISHED)
        make_master('nf-addable', owner=self.admin)

    def edit_form_segment(self, html):
        start = html.rfind('<form', 0, html.index('id="catalog-edit-form"'))
        return start, html.index('</form>', start)

    def test_no_nested_form_inside_catalog_edit_form(self):
        html = self.get(self.admin).content.decode()
        start, end = self.edit_form_segment(html)
        self.assertEqual(html[start:end].count('<form'), 1)

    def test_other_forms_render_outside_catalog_edit_form(self):
        html = self.get(self.admin).content.decode()
        _, end = self.edit_form_segment(html)
        after = html[end:]
        self.assertIn('hx-post', after)
        self.assertIn('Create New Group', after)
        self.assertIn('id="item-picker-form"', after)
        self.assertIn('id="remove-item-modal-', after)
        self.assertIn(reverse('catalog_item_restore', args=[
            self.catalog.pk, CatalogItem.objects.get(catalog=self.catalog, archived=True).pk]), after)

    def test_visibility_form_posts_every_group_but_no_item_lists(self):
        html = self.get(self.admin).content.decode()
        start = html.index('id="visibility-form"')
        segment = html[start:html.index('</form>', start)]
        self.assertIn(f'name="group_ids" value="{self.group.pk}"', segment)
        self.assertIn('name="group_names" value="Group NF"', segment)
        self.assertNotRegex(segment, r'name="(group_\d+_items|ungrouped_items)"')


class QueryCountTests(ManageBase):
    """The Manage page's query count does not grow with the number of cards
    or add-picker candidates (one batched master-metadata read, one kind
    label per (family, kind), set-based Entity-binding check for the picker)."""

    def setUp(self):
        super().setUp()
        from pipes.family.models import Family, FamilyKind
        family, _ = Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'})
        FamilyKind.objects.update_or_create(
            family=family, kind='catalog_model', defaults={'label': 'Tool', 'label_plural': 'Tools'})
        self.group = make_group(self.catalog, 'G')
        self.curator = make_user('qc-curator')
        bind(self.curator, self.catalog, 'Curator')
        self.n = 0

    def grow(self, count):
        from pipes.domain.models import EntityVersion
        for _ in range(count):
            self.n += 1
            group = self.group if self.n % 2 else None
            item = self.item(f'qc-item-{self.n}', status=S.IN_CURATION, group=group)
            # A master edit after the copy was made, so the "master changed" check runs.
            EntityVersion.objects.filter(entity=item.entity, is_current=True).update(
                metadata=meta(f'qc-item-{self.n}', description='edited master'))
            make_master(f'qc-addable-{self.n}', owner=self.admin)
            make_master(f'qc-addable-ds-{self.n}', kind='catalog_dataset', owner=self.admin)

    def count_queries(self, user):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        self.client.force_login(user)
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return len(ctx.captured_queries), response

    def assert_flat(self, user):
        self.grow(1)
        self.count_queries(user)  # warm per-process caches (ContentType, etc.)
        one, response = self.count_queries(user)
        self.grow(5)
        many, response = self.count_queries(user)
        self.assertEqual(one, many, f'{one} queries for 1 item, {many} for {self.n}')
        return response

    def test_admin_query_count_flat_with_picker_populated(self):
        response = self.assert_flat(self.admin)
        self.assertEqual(len(response.context['add_picker_masters']), 2 * self.n)
        self.assertTrue(all(i.master_changed for i in response.context['ungrouped_items']))

    def test_curator_query_count_flat(self):
        response = self.assert_flat(self.curator)
        self.assertTrue(all(i.master_changed for i in response.context['ungrouped_items']))
