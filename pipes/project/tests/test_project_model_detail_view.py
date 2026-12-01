from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.domain.models import Entity, EntityVersion, EntityRelationship


def make_project(user=None):
    e = Entity.objects.create(family='default', kind='project', name='proj1', created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': 'Hydrogen Analysis', 'title': '', 'description': 'A project',
            'owner': {'first_name': 'A', 'last_name': 'B', 'email': 'a@b.com', 'organization': 'Org'},
            'scheduled_start': '2024-01-01', 'scheduled_end': '2024-12-31',
        },
    )
    return e


def make_model_entity(name, type='Capacity Expansion', description='A model',
                      modeling_team='Alpha Team', scheduled_start='2024-01-01',
                      scheduled_end='2024-12-31', user=None):
    e = Entity.objects.create(family='default', kind='model', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={
            'name': name,
            'type': type,
            'description': description,
            'modeling_team': modeling_team,
            'scheduled_start': scheduled_start,
            'scheduled_end': scheduled_end,
        },
    )
    return e


def make_team(name, user=None):
    e = Entity.objects.create(family='default', kind='team', name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'description': '', 'members': []},
    )
    return e


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


class ProjectModelDetailViewTest(TestCase):

    def setUp(self):
        self.viewer_role = make_role('Viewer', 1)
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=self.viewer_role
        )
        self.model = make_model_entity(
            'SolarModel', type='Capacity Expansion', description='Solar capacity model'
        )
        EntityRelationship.objects.create(source=self.project, target=self.model, label='_contains')
        self.url = reverse('project_model_detail', kwargs={
            'project_pk': self.project.pk,
            'model_pk': self.model.pk,
        })
        self.client.force_login(self.user)

    def test_returns_200(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def test_context_has_project_and_model(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['entity'].pk, self.project.pk)
        self.assertEqual(response.context['model_entity'].pk, self.model.pk)

    def test_context_has_metadata(self):
        response = self.client.get(self.url)
        meta = response.context['model_meta']
        self.assertEqual(meta['name'], 'SolarModel')
        self.assertEqual(meta['type'], 'Capacity Expansion')
        self.assertEqual(meta['description'], 'Solar capacity model')

    def test_no_affiliated_team_returns_none(self):
        response = self.client.get(self.url)
        self.assertIsNone(response.context['affiliated_team'])

    def test_context_has_affiliated_team(self):
        team = make_team('Alpha Team')
        EntityRelationship.objects.create(source=self.project, target=team, label='_contains')
        EntityRelationship.objects.create(source=team, target=self.model, label='affiliated')
        response = self.client.get(self.url)
        self.assertIsNotNone(response.context['affiliated_team'])
        self.assertEqual(response.context['affiliated_team'].name, 'Alpha Team')

    def test_model_not_under_project_returns_404(self):
        other_project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=other_project.pk, role=self.viewer_role
        )
        url = reverse('project_model_detail', kwargs={
            'project_pk': other_project.pk,
            'model_pk': self.model.pk,
        })
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_affiliated_team_from_other_project_is_excluded(self):
        # A team under a different project with an affiliated edge to the model
        # must NOT appear as the affiliated_team on this project's detail page.
        other_project = make_project(self.user)
        foreign_team = make_team('Foreign Team')
        EntityRelationship.objects.create(source=other_project, target=foreign_team, label='_contains')
        EntityRelationship.objects.create(source=foreign_team, target=self.model, label='affiliated')
        response = self.client.get(self.url)
        self.assertIsNone(response.context['affiliated_team'])

    def test_unauthenticated_redirects(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_unauthorized_user_gets_403(self):
        other = User.objects.create_user(username='other', password='pass')
        self.client.force_login(other)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)


RICH_MODEL_META = {
    'name': 'Reeds',
    'display_name': 'ReEDS',
    'type': 'Capacity Expansion',
    'description': 'A capacity model. ' + 'Long description text. ' * 100,
    'modeling_team': 'Alpha Team',
    'assumptions': ['Gas price flat', 'No new tariffs'],
    'requirements': {'load_growth': 0.02, 'years': [2025, 2030]},
    'scheduled_start': '2026-03-01T00:00:00',
    'scheduled_end': '2026-10-01',
    'expected_scenarios': ['base', 'high'],
    'scenario_mappings': [
        {
            'model_scenario': 'base-case',
            'project_scenarios': ['ref-one', 'ref-two'],
            'description': 'maps base',
            'other': {'weight': 1},
        },
    ],
    'other': {'owner_note': 'keep-this-note', 'tags': ['t1', 't2']},
}


class ProjectModelDetailRichDisplayTest(TestCase):
    """The page shows every ModelSchema field through the shared display component."""

    def setUp(self):
        self.user = User.objects.create_user(username='viewer', password='pass')
        self.project = make_project(self.user)
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.user, content_type=ct, object_id=self.project.pk, role=make_role('Viewer', 1)
        )
        self.model = Entity.objects.create(family='default', kind='model', name='Reeds')
        self.version = EntityVersion.objects.create(
            entity=self.model, version=1, is_current=True, metadata=dict(RICH_MODEL_META)
        )
        EntityRelationship.objects.create(source=self.project, target=self.model, label='_contains')
        self.url = reverse('project_model_detail', args=[self.project.pk, self.model.pk])
        self.client.force_login(self.user)

    def html(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_every_model_schema_field_is_visible(self):
        html = self.html()
        for text in (
            'ReEDS', 'Capacity Expansion', 'Alpha Team', '2026-03-01', '2026-10-01',
            'Gas price flat', 'No new tariffs',            # assumptions list
            'load_growth', '0.02', '2025, 2030',           # requirements dict
            '>base</li>', '>high</li>',                      # expected scenarios list
            'base-case', 'ref-one, ref-two', 'maps base',  # scenario mappings table
            'weight: 1',                                    # nested dict cell
            'owner_note', 'keep-this-note', 't1, t2',      # other dict
        ):
            self.assertIn(text, html, text)

    def test_sections_use_the_shared_component(self):
        response = self.client.get(self.url)
        view = response.context['entity_view']
        self.assertIn('assumptions', [s['key'] for s in view['sections']])
        html = response.content.decode()
        self.assertIn('class="entity-view"', html)
        self.assertEqual(html.count('Gas price flat'), 1)  # not repeated by a hand-written row

    def test_scenario_mappings_render_as_a_table_with_the_project_scenarios_list(self):
        html = self.html()
        self.assertIn('overflow-x:auto', html)
        self.assertIn('<th scope="col">Model scenario</th>', html)
        self.assertIn('ref-one, ref-two', html)

    def test_long_description_is_not_truncated(self):
        self.assertIn(RICH_MODEL_META['description'], self.html())

    def test_user_text_is_escaped(self):
        meta = dict(RICH_MODEL_META)
        meta['name'] = '<script>alert(1)</script>'
        meta['assumptions'] = ['<script>alert(2)</script>']
        meta['other'] = {'<b>k</b>': '<img src=x onerror=alert(3)>'}
        meta['scenario_mappings'] = [{
            'model_scenario': '<script>alert(4)</script>', 'project_scenarios': ['<i>x</i>'],
        }]
        self.version.metadata = meta
        self.version.save()
        html = self.html()
        self.assertNotIn('<script>alert', html)
        self.assertNotIn('<img src=x', html)
        self.assertNotIn('<b>k</b>', html)
        self.assertIn('&lt;script&gt;alert(2)&lt;/script&gt;', html)

    def test_existing_content_is_still_present(self):
        team = make_team('Alpha Team')
        EntityRelationship.objects.create(source=self.project, target=team, label='_contains')
        EntityRelationship.objects.create(source=team, target=self.model, label='affiliated')
        run = Entity.objects.create(family='default', kind='model_run', name='Run A')
        EntityVersion.objects.create(
            entity=run, version=1, is_current=True,
            metadata={'name': 'Run A', 'version': 'v9', 'description': 'first run'},
        )
        EntityRelationship.objects.create(source=self.model, target=run, label='performs')
        html = self.html()
        self.assertIn(reverse('project_team_detail', args=[self.project.pk, team.pk]), html)
        self.assertIn('Affiliated Team', html)
        self.assertIn(reverse('project_model_run_detail', args=[self.project.pk, self.model.pk, run.pk]), html)
        self.assertIn('Run A', html)
        self.assertIn('v9', html)
        self.assertIn(reverse('project_model_list', args=[self.project.pk]), html)
        self.assertIn(reverse('project_overview', args=[self.project.pk]), html)
        self.assertIn('breadcrumb', html)

    def test_odd_stored_shapes_still_render(self):
        self.version.metadata = dict(
            RICH_MODEL_META,
            scenario_mappings='not a list of rows',
            assumptions={'not': 'a list'},
            requirements=['not', 'a', 'dict'],
            scheduled_start=20260301,
            other='plain text',
        )
        self.version.save()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'not a list of rows')
        self.assertContains(response, 'class="entity-view"')

    def test_labels_are_readable_not_field_names(self):
        html = self.html()
        for label in ('Scheduled start', 'Scheduled end', 'Modeling team', 'Display name', 'Scenario mappings',
                      'Expected scenarios'):
            self.assertIn(label, html, label)
        for raw in ('>scheduled_start<', '>modeling_team<', 'scenario_mappings</'):
            self.assertNotIn(raw, html, raw)

    def test_model_without_metadata_renders(self):
        self.version.metadata = {}
        self.version.save()
        self.assertEqual(self.client.get(self.url).status_code, 200)


class ProjectModelDetailActionsTest(TestCase):
    """Edit for Editors and above; Delete (in a centered modal) for Admins only."""

    def setUp(self):
        self.project = make_project()
        self.model = make_model_entity('SolarModel')
        EntityRelationship.objects.create(source=self.project, target=self.model, label='_contains')
        self.url = reverse('project_model_detail', args=[self.project.pk, self.model.pk])
        self.edit_url = reverse('project_model_update', args=[self.project.pk, self.model.pk])
        self.delete_url = reverse('project_model_delete', args=[self.project.pk, self.model.pk])
        ct = ContentType.objects.get_for_model(Entity)
        self.users = {}
        for username, role_name, level in (
            ('viewer', 'Viewer', 1), ('contrib', 'Contributor', 2), ('editor', 'Editor', 3), ('admin', 'Admin', 5),
        ):
            user = User.objects.create_user(username=username, password='pass')
            UserResourceBinding.objects.create(
                user=user, content_type=ct, object_id=self.project.pk, role=make_role(role_name, level)
            )
            self.users[username] = user

    def get(self, username):
        self.client.force_login(self.users[username])
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response

    def test_edit_hidden_from_viewer_and_contributor(self):
        for username in ('viewer', 'contrib'):
            response = self.get(username)
            self.assertNotContains(response, self.edit_url)
            self.assertFalse(response.context['is_editor'], username)
            self.assertNotContains(response, 'fa-gear')
            self.assertNotContains(response, 'Edit Model')

    def test_edit_visible_to_editor_and_admin(self):
        for username in ('editor', 'admin'):
            response = self.get(username)
            self.assertContains(response, f'href="{self.edit_url}"')
            self.assertContains(response, 'Edit Model')
            self.assertTrue(response.context['is_editor'], username)

    def test_add_model_run_menu_is_for_contributors_and_above(self):
        config_link = f'anchor={self.model.pk}&kind=model_run'
        self.assertNotContains(self.get('viewer'), 'kind=model_run')
        for username in ('contrib', 'editor', 'admin'):
            response = self.get(username)
            self.assertContains(response, config_link)
            self.assertContains(response, 'From Config')

    def test_delete_modal_names_the_model_and_warns_about_downstream_entities(self):
        response = self.get('admin')
        self.assertContains(response, 'Are you sure you want to delete <strong>SolarModel</strong> and all its downstream')
        self.assertContains(response, 'This action cannot be undone.')
        self.assertContains(response, f'action="{self.delete_url}"')

    def test_delete_only_for_admin(self):
        for username in ('viewer', 'contrib', 'editor'):
            response = self.get(username)
            self.assertNotContains(response, self.delete_url)
            self.assertNotContains(response, 'deleteModelModal')
            self.assertNotContains(response, 'Danger Zone')
        response = self.get('admin')
        self.assertContains(response, self.delete_url)
        self.assertContains(response, 'Danger Zone')
        self.assertContains(response, 'modal-dialog modal-dialog-centered')
        self.assertContains(response, 'id="deleteModelModal"')

    def test_edit_link_uses_the_ifac_kind_label(self):
        call_command('sync_families', verbosity=0)
        ifac_project = make_project()
        ifac_project.family = 'ifac'
        ifac_project.save()
        ifac_model = make_model_entity('IfacModel')
        ifac_model.family = 'ifac'
        ifac_model.save()
        EntityRelationship.objects.create(source=ifac_project, target=ifac_model, label='_contains')
        ct = ContentType.objects.get_for_model(Entity)
        UserResourceBinding.objects.create(
            user=self.users['editor'], content_type=ct, object_id=ifac_project.pk, role=make_role('Editor', 3)
        )
        self.client.force_login(self.users['editor'])
        session = self.client.session
        session['active_family'] = 'ifac'  # page labels follow the session's active family
        session.save()
        response = self.client.get(reverse('project_model_detail', args=[ifac_project.pk, ifac_model.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Edit Tool')
        self.assertContains(
            response, f'href="{reverse("project_model_update", args=[ifac_project.pk, ifac_model.pk])}"'
        )


class EntityViewSectionsPartialTest(TestCase):
    """Rendering rules of partials/entity-view-sections.html."""

    def render(self, view):
        from django.template.loader import render_to_string
        return render_to_string('partials/entity-view-sections.html', {'view': view})

    def test_group_has_no_badge_collection_has_one_and_large_sections_are_collapsed(self):
        html = self.render({
            'overview': [{'label': 'Name', 'text': 'a\nb'}],
            'sections': [
                {'key': 'g', 'label': 'GroupLabel', 'kind': 'pairs', 'count': 2, 'showCount': False,
                 'collapsed': False, 'pairs': [{'label': 'k', 'text': 'v'}]},
                {'key': 'l', 'label': 'ListLabel', 'kind': 'list', 'count': 6, 'collapsed': True,
                 'items': ['1', '2', '3', '4', '5', '6']},
                {'key': 't', 'label': 'TextLabel', 'kind': 'text', 'count': 1, 'collapsed': False, 'text': 'x'},
            ],
        })
        group, lst, text = html.split('<details')[1:]
        self.assertNotIn('badge', group)
        self.assertIn('open', group.split('>')[0])
        self.assertIn('badge', lst)
        self.assertNotIn('open', lst.split('>')[0])
        self.assertIn('pre-line', html)

    def test_overview_label_cell_wraps_long_unbroken_labels(self):
        html = self.render({'overview': [{'label': 'Name', 'text': 'x'}], 'sections': []})
        self.assertIn('<td class="text-muted" style="overflow-wrap:anywhere;">Name</td>', html)

    def test_http_and_https_values_are_links_everywhere_a_value_is_shown(self):
        url = 'https://github.com/nrel/pipes'
        link = f'<a href="{url}" target="_blank" rel="noopener noreferrer">{url}</a>'
        html = self.render({
            'overview': [{'label': 'Location', 'text': f'  {url}  '}],
            'sections': [
                {'key': 'p', 'label': 'P', 'kind': 'pairs', 'count': 1, 'collapsed': False,
                 'pairs': [{'label': 'k', 'text': url}]},
                {'key': 'l', 'label': 'L', 'kind': 'list', 'count': 1, 'collapsed': False, 'items': [url]},
                {'key': 't', 'label': 'T', 'kind': 'table', 'count': 1, 'collapsed': False,
                 'columns': ['c'], 'rows': [[url]]},
                {'key': 'x', 'label': 'X', 'kind': 'text', 'count': 1, 'collapsed': False, 'text': url},
            ],
        })
        self.assertEqual(html.count(link), 5)

    def test_only_a_whole_http_url_is_linked_and_never_another_scheme(self):
        for text in ('javascript:alert(1)', 'data:text/html,x', 'ftp://example.com/x',
                     'see https://example.com/x', 'https://a.com b', 'Location: https://example.com'):
            html = self.render({'overview': [{'label': 'L', 'text': text}], 'sections': []})
            self.assertNotIn('<a ', html, text)
            self.assertNotIn('href=', html, text)

    def test_a_url_is_escaped_inside_the_link(self):
        html = self.render({
            'overview': [{'label': 'L', 'text': 'https://example.com/"onmouseover=alert(1)<b>'}],
            'sections': [],
        })
        self.assertIn('href="https://example.com/&quot;onmouseover=alert(1)&lt;b&gt;"', html)
        self.assertNotIn('"onmouseover', html.replace('&quot;onmouseover', ''))
        self.assertNotIn('<b>', html)

    def test_text_that_is_not_a_url_is_escaped_as_before(self):
        html = self.render({'overview': [{'label': 'L', 'text': '<script>alert(1)</script>'}], 'sections': []})
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)

    def test_no_view_renders_nothing(self):
        self.assertEqual(self.render(None).strip(), '')
