from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole
from pipes.accounts.models import User
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem
from pipes.domain.models import Entity, EntityVersion
from pipes.family.models import Family


def _make_user(email, superuser=False):
    u = User.objects.create_user(username=email, email=email, password='pw')
    if superuser:
        u.is_superuser = True
        u.is_staff = True
        u.save()
    return u


def _make_catalog_item(family, kind, name, user):
    entity = Entity.objects.create(family=family, kind=kind, name=name)
    ev = EntityVersion.objects.create(entity=entity, version=1, metadata={'name': name})
    item = CatalogItem.objects.create(entity=entity, entity_version=ev, created_by=user)
    return item


class CatalogBrowseViewTests(TestCase):
    def setUp(self):
        self.family = Family.objects.get_or_create(name='default')[0]
        # Ensure Admin role exists so bind_catalog_creator signal fires correctly.
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        self.owner = _make_user('owner@example.com')
        self.other = _make_user('other@example.com')

        # Signal bind_catalog_creator auto-creates Admin UserResourceBinding for created_by user.
        self.catalog = Catalog.objects.create(name='Test Cat', is_public=False, created_by=self.owner)

        self.item1 = _make_catalog_item(self.family, 'catalog_model', 'ModelA', self.owner)
        self.item2 = _make_catalog_item(self.family, 'catalog_dataset', 'DatasetB', self.owner)
        self.catalog.items.add(self.item1, self.item2)

        self.group = CatalogGroup.objects.create(catalog=self.catalog, name='Group1', order=1)
        self.group.items.add(self.item1)

        self.url = reverse('catalog_browse', args=[self.catalog.pk])

    def test_anonymous_gets_404_for_private_catalog(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 404)

    def test_anonymous_can_browse_public_catalog(self):
        self.catalog.is_public = True
        self.catalog.save(update_fields=['is_public'])
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)

    def test_404_for_non_visible_catalog(self):
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 404)

    def test_owner_can_browse(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)

    def test_context_keys_present(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertIn('catalog', resp.context)
        self.assertIn('groups_with_items', resp.context)
        self.assertIn('ungrouped_items', resp.context)
        self.assertIn('is_admin', resp.context)
        self.assertIn('view_mode', resp.context)
        self.assertTrue(resp.context['right_sidebar_hidden'])

    def test_groups_with_items_structure(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        gw = resp.context['groups_with_items']
        self.assertEqual(len(gw), 1)
        self.assertEqual(gw[0]['group'], self.group)
        self.assertIn(self.item1, gw[0]['items'])

    def test_ungrouped_items(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        ungrouped = list(resp.context['ungrouped_items'])
        self.assertIn(self.item2, ungrouped)
        self.assertNotIn(self.item1, ungrouped)

    def test_view_mode_default_grid(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertEqual(resp.context['view_mode'], 'grid')

    def test_view_mode_grid(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url + '?view=grid')
        self.assertEqual(resp.context['view_mode'], 'grid')

    def test_is_admin_true_for_owner(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertTrue(resp.context['is_admin'])

    def test_is_admin_false_for_viewer(self):
        # Make catalog public so other user can see it
        self.catalog.is_public = True
        self.catalog.save()
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.context['is_admin'])

    def test_public_catalog_visible_to_logged_in_non_member(self):
        self.catalog.is_public = True
        self.catalog.save()
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)

    def test_admin_sees_single_manage_button(self):
        self.client.force_login(self.owner)
        resp = self.client.get(self.url)
        self.assertContains(resp, 'Manage')
        self.assertNotContains(resp, 'Curation')

    def test_curator_sees_manage_button_not_curation(self):
        from django.contrib.contenttypes.models import ContentType

        from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding

        AccessRole.objects.get_or_create(name='Curator', defaults={'level': 4})
        curator_role = AccessRole.objects.get(name='Curator')
        group = AccessGroup.objects.create(name='Curator Team 2')
        GroupResourceBinding.objects.create(
            group=group, content_type=ContentType.objects.get_for_model(Catalog), object_id=self.catalog.pk,
        )
        GroupMembership.objects.create(user=self.other, group=group, role=curator_role)
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertTrue(resp.context['is_curator'])
        self.assertContains(resp, 'Manage')
        self.assertNotContains(resp, 'Curation')

    def test_plain_viewer_sees_neither_button(self):
        self.catalog.is_public = True
        self.catalog.save()
        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertNotContains(resp, 'Manage')
        self.assertNotContains(resp, 'Curation')

    def test_group_scoped_curator_sees_uncurated_items_in_their_group(self):
        # Regression: a CatalogGroup-scoped curator must see their own group's
        # not-yet-curated items on the browse page, same as Admin — curation
        # status filtering must not hide items the curator is there to curate.
        from django.contrib.contenttypes.models import ContentType

        from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding

        self.catalog.is_public = True
        self.catalog.save()

        AccessRole.objects.get_or_create(name='Curator', defaults={'level': 4})
        curator_role = AccessRole.objects.get(name='Curator')
        group_curator_group = AccessGroup.objects.create(name='Group1 Curators')
        GroupResourceBinding.objects.create(
            group=group_curator_group,
            content_type=ContentType.objects.get_for_model(CatalogGroup),
            object_id=self.group.pk,
        )
        GroupMembership.objects.create(user=self.other, group=group_curator_group, role=curator_role)

        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        gw = resp.context['groups_with_items']
        self.assertEqual(len(gw), 1)
        self.assertIn(self.item1, gw[0]['items'])

    def test_group_scoped_curator_does_not_see_other_groups_uncurated_items(self):
        # Regression: a CatalogGroup-scoped curator must NOT see another
        # group's not-yet-curated items — curator scoping is per-section, not
        # catalog-wide, unless the curator is bound at the catalog level.
        from django.contrib.contenttypes.models import ContentType

        from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding

        self.catalog.is_public = True
        self.catalog.save()

        other_group = CatalogGroup.objects.create(catalog=self.catalog, name='Group2', order=2)
        other_item = _make_catalog_item(self.family, 'catalog_model', 'ModelC', self.owner)
        self.catalog.items.add(other_item)
        other_group.items.add(other_item)
        # other_item has no CatalogCurationItem row at all — uncurated.

        AccessRole.objects.get_or_create(name='Curator', defaults={'level': 4})
        curator_role = AccessRole.objects.get(name='Curator')
        group_curator_group = AccessGroup.objects.create(name='Group1 Curators')
        GroupResourceBinding.objects.create(
            group=group_curator_group,
            content_type=ContentType.objects.get_for_model(CatalogGroup),
            object_id=self.group.pk,
        )
        GroupMembership.objects.create(user=self.other, group=group_curator_group, role=curator_role)

        self.client.force_login(self.other)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        gw_by_name = {gd['group'].name: gd['items'] for gd in resp.context['groups_with_items']}
        self.assertIn(self.item1, gw_by_name['Group1'])
        self.assertNotIn(other_item, gw_by_name.get('Group2', []))


class CatalogBrowseCardStatusLayoutTest(TestCase):
    """Requirement: curation/publication status renders at the bottom of
    each card, below a divider separating it from the description — same
    treatment as the catalog Manage page's cards."""

    def setUp(self):
        self.family = Family.objects.get_or_create(name='default')[0]
        AccessRole.objects.get_or_create(name='Admin', defaults={'level': 5})
        self.owner = _make_user('status_owner@example.com')
        self.catalog = Catalog.objects.create(name='Status Cat', is_public=False, created_by=self.owner)
        self.item = _make_catalog_item(self.family, 'catalog_model', 'StatusModel', self.owner)
        self.item.entity_version.metadata['description'] = 'a description'
        self.item.entity_version.save(update_fields=['metadata'])
        self.catalog.items.add(self.item)
        self.url = reverse('catalog_browse', args=[self.catalog.pk])

    def test_status_badge_renders_after_description_with_divider(self):
        self.client.force_login(self.owner)
        response = self.client.get(self.url)
        html = response.content.decode()

        card_start = html.index('catalog-card-name')
        card_end = html.index('</a>', card_start)
        card_segment = html[card_start:card_end]

        description_pos = card_segment.index('catalog-card-description')
        divider_pos = card_segment.index('catalog-card-status-divider')
        status_row_pos = card_segment.index('catalog-card-status-row')
        self.assertLess(description_pos, divider_pos)
        self.assertLess(divider_pos, status_row_pos)
        self.assertIn('Uncurated', card_segment)

    def test_approved_public_badge_renders_for_admin(self):
        from pipes.catalog.models import CatalogCurationItem

        CatalogCurationItem.objects.filter(catalog=self.catalog, item=self.item).update(
            status=CatalogCurationItem.Status.CURATED
        )
        CatalogItem.objects.filter(pk=self.item.pk).update(approved_public=True)

        self.client.force_login(self.owner)
        response = self.client.get(self.url)
        self.assertContains(response, 'Approved for Public')

    def test_status_badges_absent_for_non_admin(self):
        other = _make_user('status_other@example.com')
        from pipes.catalog.models import CatalogCurationItem
        CatalogCurationItem.objects.filter(catalog=self.catalog, item=self.item).update(
            status=CatalogCurationItem.Status.CURATED
        )
        self.catalog.is_public = True
        self.catalog.save(update_fields=['is_public'])

        self.client.force_login(other)
        response = self.client.get(self.url)
        self.assertNotContains(response, 'catalog-card-status-divider')
