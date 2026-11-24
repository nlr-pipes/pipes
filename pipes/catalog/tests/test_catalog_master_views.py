from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import UserResourceBinding
from pipes.catalog.models import CatalogItemStatus
from pipes.catalog.tests.factories import (
    bind, default_metadata, make_catalog, make_catalog_item, make_master, make_roles, make_user,
)
from pipes.domain.models import Entity, EntityVersion

S = CatalogItemStatus


def master_url(entity, suffix='', kind='model'):
    return reverse(f'mycatalog_{kind}_master{suffix}', kwargs={'entity_pk': entity.pk})


class MasterBase(TestCase):
    def setUp(self):
        from pipes.family.models import Family, FamilyKind
        family, _ = Family.objects.get_or_create(
            name='default',
            defaults={'display_name': 'Default', 'version': '1.0.0',
                      'validator': 'pipes.family.contrib.default.validators.DefaultValidator'})
        FamilyKind.objects.update_or_create(
            family=family, kind='catalog_model', defaults={'label': 'Tool', 'label_plural': 'Tools'})
        make_roles()
        self.owner = make_user('owner')
        self.catalog = make_catalog('Cat', is_public=False, admin=self.owner)
        self.master = make_master('m1', owner=self.owner)
        self.item = make_catalog_item(self.catalog, self.master)


class DetailTests(MasterBase):
    def test_owner_sees_master_content_and_catalog_chips(self):
        self.client.force_login(self.owner)
        resp = self.client.get(master_url(self.master))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.context['can_see_content'])
        self.assertTrue(resp.context['can_edit'])
        self.assertTrue(resp.context['sections'])
        self.assertEqual([c['catalog_name'] for c in resp.context['chips']], ['Cat'])
        self.assertContains(resp, 'Curation Required')
        self.assertContains(resp, 'Collaborators')

    def test_non_bound_viewer_sees_name_and_chips_only(self):
        viewer = make_user('viewer')
        bind(viewer, self.catalog, 'Viewer')
        self.client.force_login(viewer)
        resp = self.client.get(master_url(self.master))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.context['can_see_content'])
        self.assertNotIn('sections', resp.context)
        self.assertEqual(len(resp.context['chips']), 1)
        self.assertNotContains(resp, 'Collaborators')

    def test_stranger_without_visible_copy_404(self):
        stranger = make_user('stranger')
        self.client.force_login(stranger)
        self.assertEqual(self.client.get(master_url(self.master)).status_code, 404)

    def test_wrong_kind_404(self):
        self.client.force_login(self.owner)
        resp = self.client.get(master_url(self.master, kind='dataset'))
        self.assertEqual(resp.status_code, 404)

    def test_archived_chip_shown_to_catalog_admin(self):
        other = make_catalog('Other', admin=self.owner)
        make_catalog_item(other, self.master, archived=True)
        self.client.force_login(self.owner)
        chips = self.client.get(master_url(self.master)).context['chips']
        # Newest update first.
        self.assertEqual([(c['catalog_name'], c['archived']) for c in chips],
                         [('Other', True), ('Cat', False)])

    def test_item_page_links_to_master_when_visible(self):
        self.client.force_login(self.owner)
        resp = self.client.get(reverse('mycatalog_model_detail', kwargs={'pk': self.item.pk}))
        self.assertEqual(resp.context['master_url'], master_url(self.master))


class MasterLayoutTests(MasterBase):
    def html(self, user):
        self.client.force_login(user)
        return self.client.get(master_url(self.master)).content.decode()

    def test_go_back_then_actions_with_edit_and_retire(self):
        html = self.html(self.owner)
        self.assertLess(html.index('Go back'), html.index('id="master-actions"'))
        menu = html[html.index('id="master-actions"'):]
        menu = menu[:menu.index('</ul>')]
        self.assertIn('Edit master version', menu)
        self.assertIn('data-bs-target="#deleteModal"', menu)
        self.assertIn('Retire master', menu)  # a catalog still holds a copy

    def test_actions_hidden_for_viewer_without_master_rights(self):
        viewer = make_user('layoutviewer')
        bind(viewer, self.catalog, 'Viewer')
        html = self.html(viewer)
        self.assertNotIn('id="master-actions"', html)

    def test_master_page_shows_every_stored_field(self):
        meta = dict(default_metadata('m1'), description='MASTER-DESC-TEXT',
                    requirements={'temporal_resolution': 'annual'}, other={'license': 'open'})
        self.master.current_version.__class__.objects.filter(entity=self.master).update(metadata=meta)
        self.client.force_login(self.owner)
        resp = self.client.get(master_url(self.master))
        # The description sits above the generic table, which leaves it out.
        self.assertContains(resp, 'MASTER-DESC-TEXT')
        shown = set()
        for section in resp.context['sections']:
            shown.add(section['title'])
            shown.update(row[0] for row in section.get('rows', []))
        shown.update(s['title'] for s in resp.context['team_contact_sections'])
        missing = set(meta) - shown - {'name', 'display_name', 'description'}
        self.assertEqual(missing, set())

    def test_master_page_has_no_curation_status(self):
        html = self.html(self.owner)
        header = html[:html.index('id="master-version"')]
        self.assertNotIn('Version Initialized', header)

    def test_master_version_shown_under_the_title(self):
        html = self.html(self.owner)
        block = html[html.index('id="master-version"'):]
        self.assertIn('Master version', block)
        self.assertIn('<span class="catalog-item-version-name">v1</span>', block)

    def test_versions_table_shows_version_name_catalog_and_last_updated(self):
        from pipes.catalog.helpers import lifecycle
        item = lifecycle.set_version_name(self.item, self.owner, '2026.1')
        html = self.html(self.owner)
        table = html[html.index('id="master-versions"'):]
        table = table[:table.index('</table>')]
        self.assertIn('>Versions</h6>', table)
        self.assertNotIn('In catalogs</h6>', html)
        for header in ('Version name', 'In catalogs', 'Last updated'):
            self.assertIn(f'>{header}</th>', table)
        self.assertIn('2026.1', table)
        self.assertIn('>Cat</a>', table)
        from django.utils import dateformat, timezone
        stamp = dateformat.format(timezone.localtime(item.updated_at), 'c')
        self.assertIn(f'datetime="{stamp}"', table)

    def test_master_version_is_the_first_row(self):
        other = make_catalog('Newer', admin=self.owner)
        make_catalog_item(other, self.master)
        html = self.html(self.owner)
        body = html[html.index('id="master-versions"'):]
        body = body[body.index('<tbody>'):body.index('</tbody>')]
        first_row = body[:body.index('</tr>')]
        self.assertIn('id="master-version-row"', first_row)
        # No metadata version: the default name, never the row number or schema version.
        self.assertIn('Master version', first_row)
        self.assertNotIn('v1', first_row)
        self.assertLess(body.index('master-version-row'), body.index('>Newer</a>'))
        self.assertLess(body.index('master-version-row'), body.index('>Cat</a>'))

    def test_master_row_uses_metadata_version_when_set(self):
        meta = dict(self.master.current_version.metadata, version='2026.3')
        EntityVersion.objects.filter(entity=self.master).update(metadata=meta)
        html = self.html(self.owner)
        row = html[html.index('id="master-version-row"'):]
        row = row[:row.index('</tr>')]
        self.assertIn('2026.3', row)
        self.assertNotIn('Master version', row)

    def test_master_row_shown_to_viewer_without_master_access(self):
        viewer = make_user('rowviewer')
        bind(viewer, self.catalog, 'Viewer')
        self.assertIn('id="master-version-row"', self.html(viewer))

    def test_versions_table_marks_unnamed_copy(self):
        html = self.html(self.owner)
        table = html[html.index('id="master-versions"'):]
        self.assertIn('Unnamed', table[:table.index('</table>')])

    def test_team_contacts_sit_under_the_metadata_title(self):
        html = self.html(self.owner)
        self.assertLess(html.index('id="master-versions"'), html.index('Metadata</h5>'))
        self.assertLess(html.index('Metadata</h5>'), html.index('Team, Authors'))
        self.assertLess(html.index('Team, Authors'), html.index('k-detail-table'))


class EditTests(MasterBase):
    def _post(self, description='new desc'):
        meta = dict(self.master.current_version.metadata)
        return self.client.post(master_url(self.master, '_edit'), {
            'name': meta['name'], 'catalog_schema': 'default_catalog_model', 'type': meta['type'], 'description': description,
        })

    def test_editor_can_edit_master_in_place_no_new_version(self):
        editor = make_user('editor')
        bind(editor, self.master, 'Editor')
        self.client.force_login(editor)
        self.assertEqual(self.client.get(master_url(self.master, '_edit')).status_code, 200)
        resp = self._post()
        self.assertEqual(resp.status_code, 302, getattr(resp, 'context', None) and resp.context.get('error'))
        self.assertEqual(EntityVersion.objects.filter(entity=self.master).count(), 1)
        version = self.master.current_version
        version.refresh_from_db()
        self.assertEqual(version.metadata['description'], 'new desc')
        self.assertEqual(version.updated_by, editor)

    def test_viewer_cannot_edit_master(self):
        viewer = make_user('viewer')
        bind(viewer, self.master, 'Viewer')
        self.client.force_login(viewer)
        self.assertEqual(self.client.get(master_url(self.master, '_edit')).status_code, 403)
        self.assertEqual(self._post().status_code, 403)

    def test_catalog_admin_without_entity_binding_cannot_edit_master(self):
        admin = make_user('cadmin')
        bind(admin, self.catalog, 'Admin')
        self.client.force_login(admin)
        self.assertEqual(self.client.get(master_url(self.master, '_edit')).status_code, 403)

    def test_edit_master_does_not_change_catalog_copies(self):
        before = dict(self.item.pending_metadata)
        self.client.force_login(self.owner)
        self.assertEqual(self._post().status_code, 302)
        self.item.refresh_from_db()
        self.assertEqual(self.item.pending_metadata, before)

    def test_retired_master_edit_404(self):
        self.master.is_active = False
        self.master.save()
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(master_url(self.master, '_edit')).status_code, 404)
        self.assertEqual(self._post().status_code, 404)

    def test_unsynced_family_master_edit_refused(self):
        e = make_master('u1', family='nofamily', owner=self.owner)
        self.client.force_login(self.owner)
        resp = self.client.post(master_url(e, '_edit'), {'name': 'u1'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "No schema is registered for family")
        e.current_version.refresh_from_db()
        self.assertEqual(e.current_version.metadata['name'], 'u1')

    def test_unsynced_family_master_page_renders(self):
        e = make_master('u2', family='nofamily', owner=self.owner)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(master_url(e)).status_code, 200)


class DeleteTests(MasterBase):
    def test_delete_master_in_a_catalog_retires_and_keeps_copies(self):
        self.client.force_login(self.owner)
        resp = self.client.post(master_url(self.master, '_delete'), follow=True)
        self.assertRedirects(resp, reverse('mycatalog_model_list'))
        self.master.refresh_from_db()
        self.assertFalse(self.master.is_active)
        self.item.refresh_from_db()
        self.assertIn('Master retired', self.item.note)
        self.assertContains(resp, 'Retired. 1 catalog still holds a copy.')

    def test_retire_message_pluralises_catalogs(self):
        make_catalog_item(make_catalog('Cat2', admin=self.owner), self.master)
        self.client.force_login(self.owner)
        resp = self.client.post(master_url(self.master, '_delete'), follow=True)
        self.assertContains(resp, 'Retired. 2 catalogs still hold a copy.')

    def test_re_retire_writes_no_history_and_says_already_retired(self):
        self.client.force_login(self.owner)
        self.client.post(master_url(self.master, '_delete'), follow=True)  # consumes its message
        self.item.refresh_from_db()
        note_after_first = self.item.note
        self.assertEqual(note_after_first.count('Master retired'), 1)
        resp = self.client.post(master_url(self.master, '_delete'), follow=True)
        self.assertRedirects(resp, reverse('mycatalog_model_list'))
        self.assertContains(resp, 'This master is already retired.')
        self.assertNotContains(resp, 'still hold')
        self.item.refresh_from_db()
        self.assertEqual(self.item.note, note_after_first)
        self.assertTrue(Entity.objects.filter(pk=self.master.pk).exists())

    def test_retired_master_page_hides_delete_button(self):
        Entity.objects.filter(pk=self.master.pk).update(is_active=False)
        self.client.force_login(self.owner)
        resp = self.client.get(master_url(self.master))
        self.assertFalse(resp.context.get('can_delete'))
        self.assertNotContains(resp, 'data-bs-target="#deleteModal"')

    def test_dialog_says_retire_when_copies_are_invisible_to_viewer(self):
        # An Entity Admin with no binding on the (private) catalog sees no
        # chip, but the master still has a copy, so Delete retires it.
        entity_admin = make_user('entity-admin')
        bind(entity_admin, self.master, 'Admin')
        self.client.force_login(entity_admin)
        resp = self.client.get(master_url(self.master))
        self.assertEqual(resp.context['chips'], [])
        self.assertTrue(resp.context['has_copies'])
        self.assertContains(resp, 'This retires')
        self.assertNotContains(resp, 'This permanently deletes')

    def test_dialog_says_delete_when_no_copies_exist(self):
        e = make_master('solo', owner=self.owner)
        self.client.force_login(self.owner)
        resp = self.client.get(master_url(e))
        self.assertFalse(resp.context['has_copies'])
        self.assertContains(resp, 'This permanently deletes')

    def test_delete_master_in_no_catalog_hard_deletes(self):
        e = make_master('solo', owner=self.owner)
        self.client.force_login(self.owner)
        resp = self.client.post(master_url(e, '_delete'))
        self.assertRedirects(resp, reverse('mycatalog_model_list'), fetch_redirect_response=False)
        self.assertFalse(Entity.objects.filter(pk=e.pk).exists())
        self.assertFalse(EntityVersion.objects.filter(entity_id=e.pk).exists())

    def test_delete_requires_entity_admin(self):
        editor = make_user('editor')
        bind(editor, self.master, 'Editor')
        self.client.force_login(editor)
        self.assertEqual(self.client.post(master_url(self.master, '_delete')).status_code, 403)
        self.assertTrue(Entity.objects.get(pk=self.master.pk).is_active)

    def test_delete_get_not_allowed(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(master_url(self.master, '_delete')).status_code, 405)
