import re

from django.contrib.auth.models import AnonymousUser, User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.catalog.tests.factories import (
    bind, make_catalog, make_catalog_item, make_master, make_roles, make_user,
)
from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.models import Family


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_entity(family, kind, name, user=None, metadata=None):
    e = Entity.objects.create(family=family, kind=kind, name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata=metadata if metadata is not None else {'name': name, 'title': name + ' title'},
    )
    return e


def bind_user(user, entity):
    ct = ContentType.objects.get_for_model(Entity)
    role = make_role('Viewer', 1)
    UserResourceBinding.objects.create(user=user, content_type=ct, object_id=entity.pk, role=role)


def bind_via_group(user, resource, role_name='Viewer'):
    role = make_roles()[role_name]
    group = AccessGroup.objects.create(name=f'g-{user.username}-{resource.pk}')
    GroupMembership.objects.create(user=user, group=group, role=role)
    GroupResourceBinding.objects.create(
        group=group, content_type=ContentType.objects.get_for_model(type(resource)),
        object_id=resource.pk,
    )


def link_(source, target, label):
    EntityRelationship.objects.create(source=source, target=target, label=label)


def build_project(name, owner=None, suffix=''):
    """project → run → model → model run → dataset → task, plus a team."""
    s = suffix
    project = make_entity('default', 'project', name, owner)
    run = make_entity('default', 'project_run', f'Run{s}', owner)
    model = make_entity('default', 'model', f'Model{s}', owner,
                        {'name': f'Model{s}', 'description': f'model desc{s}'})
    model_run = make_entity('default', 'model_run', f'ModelRun{s}', owner)
    dataset = make_entity('default', 'dataset', f'Dataset{s}', owner)
    task = make_entity('default', 'task', f'Task{s}', owner,
                       {'name': f'Task{s}', 'status': 'PENDING'})
    team = make_entity('default', 'team', f'Team{s}', owner)
    link_(project, run, 'runs')
    link_(run, model, 'requires')
    link_(model, model_run, 'performs')
    link_(model_run, dataset, 'produced')
    link_(dataset, task, 'used')
    link_(project, team, '_contains')
    link_(team, model, 'affiliated')
    return dict(project=project, run=run, model=model, model_run=model_run,
                dataset=dataset, task=task, team=team)


def hrefs(text):
    return re.findall(r'href="([^"]+)"', text)


class _Base(TestCase):
    def setUp(self):
        Family.objects.get_or_create(name='default', defaults={'display_name': 'Default'})
        self.user = User.objects.create_user(username='u1', password='pass')
        self.other = User.objects.create_user(username='u2', password='pass')


class SearchProjectsToolTest(_Base):
    def setUp(self):
        super().setUp()
        self.project = make_entity('default', 'project', 'Alpha Project', self.user)

    def test_returns_accessible_project(self):
        from pipes.assistant.tools.project import search_projects
        bind_user(self.user, self.project)
        self.assertIn('Alpha Project', search_projects(self.user, 'Alpha'))

    def test_group_binding_gives_access(self):
        from pipes.assistant.tools.project import search_projects
        bind_via_group(self.user, self.project)
        self.assertIn('Alpha Project', search_projects(self.user, ''))

    def test_excludes_inaccessible_project(self):
        from pipes.assistant.tools.project import search_projects
        self.assertNotIn('Alpha Project', search_projects(self.user, ''))

    def test_creator_without_binding_has_no_access(self):
        from pipes.assistant.tools.project import search_projects
        self.assertIn('No accessible', search_projects(self.user, 'Alpha'))

    def test_superuser_sees_all(self):
        from pipes.assistant.tools.project import search_projects
        su = User.objects.create_superuser(username='su', password='pass')
        self.assertIn('Alpha Project', search_projects(su, ''))

    def test_inactive_superuser_sees_nothing(self):
        from pipes.assistant.tools.project import search_projects
        su = User.objects.create_superuser(username='su2', password='pass', is_active=False)
        self.assertIn('No accessible', search_projects(su, ''))

    def test_anonymous_sees_nothing(self):
        from pipes.assistant.tools.project import search_projects
        self.assertIn('No accessible', search_projects(AnonymousUser(), ''))

    def test_other_family_excluded(self):
        from pipes.assistant.tools.project import search_projects
        Family.objects.get_or_create(name='gsc', defaults={'display_name': 'GSC'})
        bind_user(self.user, self.project)
        self.assertIn('No accessible', search_projects(self.user, '', family='gsc'))

    def test_search_does_not_match_old_versions(self):
        from pipes.assistant.tools.project import search_projects
        bind_user(self.user, self.project)
        EntityVersion.objects.filter(entity=self.project).update(is_current=False)
        EntityVersion.objects.create(
            entity=self.project, version=2, is_current=True,
            metadata={'name': 'Alpha Project', 'title': 'current'})
        EntityVersion.objects.filter(entity=self.project, version=1).update(
            metadata={'title': 'oldsecretword'})
        self.assertIn('No accessible', search_projects(self.user, 'oldsecretword'))

    def test_shows_stage(self):
        from pipes.assistant.tools.project import search_projects
        bind_user(self.user, self.project)
        self.assertIn('Stage: Planning', search_projects(self.user, ''))


class GetProjectDetailToolTest(_Base):
    def setUp(self):
        super().setUp()
        self.parts = build_project('Beta Project', self.user)
        self.project = self.parts['project']
        bind_user(self.user, self.project)

    def test_returns_project_detail(self):
        from pipes.assistant.tools.project import get_project_detail
        result = get_project_detail(self.user, 'Beta Project')
        self.assertIn('Beta Project', result)
        self.assertIn('Run', result)
        self.assertIn('Model', result)
        self.assertIn('Team', result)

    def test_returns_not_found_for_inaccessible(self):
        from pipes.assistant.tools.project import get_project_detail
        result = get_project_detail(self.other, 'Beta Project')
        self.assertIn('not found', result.lower())

    def test_not_found_by_pk_for_inaccessible(self):
        from pipes.assistant.tools.project import get_project_detail
        result = get_project_detail(self.other, str(self.project.pk))
        self.assertIn('not found', result.lower())
        self.assertNotIn('Beta Project', result.replace("'" + str(self.project.pk) + "'", ''))

    def test_prefers_exact_name_over_partial(self):
        from pipes.assistant.tools.project import get_project_detail
        longer = make_entity('default', 'project', 'Beta Project Two', self.user)
        bind_user(self.user, longer)
        self.assertIn('Beta Project', get_project_detail(self.user, 'Beta Project').splitlines()[0])
        self.assertNotIn('Beta Project Two', get_project_detail(self.user, 'Beta Project').splitlines()[0])


class ProjectEntityToolsTest(_Base):
    """Detail tools for every kind: only through an accessible project, and every link opens."""

    def setUp(self):
        super().setUp()
        self.a = build_project('Project A', self.user, suffix='A')
        self.b = build_project('Project B', self.user, suffix='B')
        make_roles()
        bind_via_group(self.user, self.a['project'], 'Editor')

    def test_details_for_every_kind(self):
        from pipes.assistant.tools import project as tools
        calls = [
            (tools.get_project_run_detail, 'RunA', 'Project Run: '),
            (tools.get_model_detail, 'ModelA', 'Model: '),
            (tools.get_model_run_detail, 'ModelRunA', 'Model Run: '),
            (tools.get_dataset_detail, 'DatasetA', 'Dataset: '),
            (tools.get_task_detail, 'TaskA', 'Task: '),
        ]
        for fn, name, head in calls:
            result = fn(self.user, name)
            self.assertTrue(result.startswith(head), (name, result))
            self.assertIn(name, result)

    def test_other_project_is_never_returned(self):
        from pipes.assistant.tools import project as tools
        for fn, name in [
            (tools.get_project_detail, 'Project B'),
            (tools.get_project_run_detail, 'RunB'),
            (tools.get_model_detail, 'ModelB'),
            (tools.get_model_run_detail, 'ModelRunB'),
            (tools.get_dataset_detail, 'DatasetB'),
            (tools.get_task_detail, 'TaskB'),
        ]:
            result = fn(self.user, name)
            self.assertIn('not found or not accessible', result, name)
        for key in ('run', 'model', 'model_run', 'dataset', 'task'):
            fn = {'run': tools.get_project_run_detail, 'model': tools.get_model_detail,
                  'model_run': tools.get_model_run_detail, 'dataset': tools.get_dataset_detail,
                  'task': tools.get_task_detail}[key]
            self.assertIn('not found', fn(self.user, str(self.b[key].pk)).lower(), key)

    def test_every_link_opens_for_the_user(self):
        from pipes.assistant.tools import project as tools
        self.client.force_login(self.user)
        outputs = [
            tools.get_project_detail(self.user, 'Project A'),
            tools.get_project_run_detail(self.user, 'RunA'),
            tools.get_model_detail(self.user, 'ModelA'),
            tools.get_model_run_detail(self.user, 'ModelRunA'),
            tools.get_dataset_detail(self.user, 'DatasetA'),
            tools.get_task_detail(self.user, 'TaskA'),
        ] + [tools.search_project_entities(self.user, k, '') for k in tools.SEARCHABLE_KINDS]
        urls = set()
        for out in outputs:
            urls.update(hrefs(out))
        self.assertTrue(len(urls) >= 7, urls)
        for url in sorted(urls):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_search_entities_scoped_to_accessible_projects(self):
        from pipes.assistant.tools.project import SEARCHABLE_KINDS, search_project_entities
        for kind in SEARCHABLE_KINDS:
            result = search_project_entities(self.user, kind, '')
            self.assertNotIn('B</a>', result, kind)
            self.assertIn('A</a>', result, kind)

    def test_search_entities_rejects_unknown_kind(self):
        from pipes.assistant.tools.project import search_project_entities
        self.assertIn('Unsupported', search_project_entities(self.user, 'project', ''))
        self.assertIn('Unsupported', search_project_entities(self.user, 'catalog_model', ''))

    def test_shared_model_does_not_reveal_inaccessible_project(self):
        """A model required by a run of project B as well: B's names never appear."""
        from pipes.assistant.tools.project import get_model_detail
        link_(self.b['run'], self.a['model'], 'requires')
        result = get_model_detail(self.user, 'ModelA')
        self.assertNotIn('Project B', result)
        self.assertNotIn('RunB', result)

    def test_team_of_other_project_not_shown_as_affiliated(self):
        from pipes.assistant.tools.project import get_model_detail
        link_(self.b['team'], self.a['model'], 'affiliated')
        self.assertNotIn('TeamB', get_model_detail(self.user, 'ModelA'))

    def test_binding_on_child_entity_alone_gives_no_access(self):
        from pipes.assistant.tools.project import get_model_detail
        bind_user(self.other, self.a['model'])
        self.assertIn('not found', get_model_detail(self.other, 'ModelA').lower())

    def test_project_detail_lists_stage(self):
        from pipes.assistant.tools.project import get_project_detail
        # The model has a model run, so the model, run and project are In Progress.
        result = get_project_detail(self.user, 'Project A')
        self.assertIn('Stage: In Progress', result)
        self.assertNotIn('Stage: Planning', result)

    def test_underscore_keys_are_not_shown(self):
        from pipes.assistant.tools.project import get_model_detail
        EntityVersion.objects.filter(entity=self.a['model']).update(
            metadata={'name': 'ModelA', '_entity_pk': 99, '_kind_label': 'Model'})
        result = get_model_detail(self.user, 'ModelA')
        self.assertNotIn('_entity_pk', result)
        self.assertNotIn('_kind_label', result)

    def test_output_is_capped(self):
        from pipes.assistant.helpers.format import MAX_OUTPUT_CHARS
        from pipes.assistant.tools.project import get_model_detail
        EntityVersion.objects.filter(entity=self.a['model']).update(
            metadata={'name': 'ModelA', 'description': 'x' * (MAX_OUTPUT_CHARS * 2)})
        self.assertLess(len(get_model_detail(self.user, 'ModelA')), MAX_OUTPUT_CHARS + 200)


def make_default_family():
    """The default family with its validator, which the catalog pages need to render."""
    from pipes.family.models import FamilyKind
    family, _ = Family.objects.get_or_create(
        name='default',
        defaults={'display_name': 'Default', 'version': '1.0.0',
                  'validator': 'pipes.family.contrib.default.validators.DefaultValidator'})
    FamilyKind.objects.update_or_create(
        family=family, kind='catalog_model', defaults={'label': 'Tool', 'label_plural': 'Tools'})
    return family


class SearchCatalogToolTest(TestCase):
    def setUp(self):
        make_default_family()
        self.user = User.objects.create_user(username='cu', password='pass')
        self.entity = make_master('ToolA')
        self.catalog = make_catalog('Main', is_public=True)
        self.item = make_catalog_item(
            self.catalog, self.entity, status='published', approved_public=True)

    def test_search_catalog_returns_live_copies_with_catalog_name(self):
        from pipes.assistant.tools.catalog import search_catalog
        result = search_catalog(self.user, 'ToolA', kind='catalog_model')
        self.assertIn('ToolA', result)
        self.assertIn('Main', result)
        self.assertIn(f'/catalog/models/{self.item.pk}/', result)
        self.assertIn('Published', result)
        self.assertIn('Approved Public', result)

    def test_search_catalog_never_returns_pending_text(self):
        from pipes.assistant.tools.catalog import search_catalog
        live = dict(self.item.live_metadata)
        pending = dict(live, name='SecretPending', description='pendingonlytext')
        self.item.pending_metadata = pending
        self.item.status = 'uncurated'
        self.item.save()
        self.assertIn('ToolA', search_catalog(self.user, 'ToolA'))
        self.assertNotIn('SecretPending', search_catalog(self.user, ''))
        self.assertIn('No', search_catalog(self.user, 'pendingonlytext'))

    def test_pending_update_status_only_for_curators(self):
        from pipes.assistant.tools.catalog import search_catalog
        pending = dict(self.item.live_metadata, description='newer')
        self.item.pending_metadata = pending
        self.item.status = 'in_curation'
        self.item.save()
        self.assertNotIn('pending update', search_catalog(self.user, 'ToolA'))
        curator = make_user('curator')
        bind(curator, self.catalog, 'Curator')
        self.assertIn('pending update: In Curation', search_catalog(curator, 'ToolA'))

    def test_master_name_alone_does_not_match(self):
        from pipes.assistant.tools.catalog import search_catalog
        Entity.objects.filter(pk=self.entity.pk).update(name='RenamedMasterOnly')
        self.assertIn('No', search_catalog(self.user, 'RenamedMasterOnly'))

    def test_private_catalog_hidden_without_role(self):
        from pipes.assistant.tools.catalog import search_catalog, search_catalogs
        private = make_catalog('Hidden', is_public=False)
        make_catalog_item(private, make_master('PrivTool'), status='published')
        self.assertNotIn('PrivTool', search_catalog(self.user, ''))
        self.assertNotIn('PrivTool', search_catalog(self.user, 'PrivTool'))
        self.assertNotIn('Hidden', search_catalogs(self.user, ''))

    def test_private_catalog_visible_to_bound_viewer(self):
        from pipes.assistant.tools.catalog import search_catalog, search_catalogs
        private = make_catalog('Hidden', is_public=False)
        make_catalog_item(private, make_master('PrivTool'), status='published')
        bind(self.user, private, 'Viewer')
        self.assertIn('PrivTool', search_catalog(self.user, 'PrivTool'))
        self.assertIn('Hidden', search_catalogs(self.user, ''))

    def test_status_only_row_only_for_bound_viewer_and_never_searched(self):
        from pipes.assistant.tools.catalog import search_catalog
        entity = make_master('NotYetTool')
        make_catalog_item(self.catalog, entity, status='uncurated')
        # Public membership alone never reveals an unpublished item.
        self.assertNotIn('NotYetTool', search_catalog(self.user, ''))
        bind(self.user, self.catalog, 'Viewer')
        listed = search_catalog(self.user, '')
        self.assertIn('NotYetTool', listed)
        self.assertIn('status only', listed)
        self.assertIn('No', search_catalog(self.user, 'NotYetTool'))

    def test_archived_item_hidden(self):
        from pipes.assistant.tools.catalog import search_catalog
        bind(self.user, self.catalog, 'Admin')
        make_catalog_item(self.catalog, make_master('GoneTool'), status='published', archived=True)
        self.assertNotIn('GoneTool', search_catalog(self.user, ''))

    def test_anonymous_sees_only_public_approved(self):
        from pipes.assistant.tools.catalog import search_catalog
        make_catalog_item(self.catalog, make_master('PublishedOnly'), status='published')
        anon = AnonymousUser()
        result = search_catalog(anon, '')
        self.assertIn('ToolA', result)
        self.assertNotIn('PublishedOnly', result)

    def test_empty_when_no_results(self):
        from pipes.assistant.tools.catalog import search_catalog
        self.assertIn('No', search_catalog(self.user, 'NoSuchTool', kind='catalog_model'))

    def test_unsupported_kind(self):
        from pipes.assistant.tools.catalog import search_catalog
        self.assertIn('Unsupported', search_catalog(self.user, '', kind='project'))

    def test_links_open_for_user(self):
        from pipes.assistant.tools.catalog import search_catalog, search_catalogs
        self.client.force_login(self.user)
        urls = set(hrefs(search_catalog(self.user, 'ToolA')) + hrefs(search_catalogs(self.user, '')))
        self.assertTrue(urls)
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)


class GetCatalogItemDetailToolTest(TestCase):
    def setUp(self):
        make_default_family()
        self.user = User.objects.create_user(username='cu', password='pass')
        self.catalog = make_catalog('Main', is_public=True)
        self.entity = make_master('ToolA')
        self.item = make_catalog_item(self.catalog, self.entity, status='published')
        pending = dict(self.item.live_metadata, description='PENDINGTEXT')
        self.item.pending_metadata = pending
        self.item.status = 'in_curation'
        self.item.save()

    def test_live_detail_hides_pending_from_plain_viewer(self):
        from pipes.assistant.tools.catalog import get_catalog_item_detail
        result = get_catalog_item_detail(self.user, 'ToolA')
        self.assertIn('Curated (live) metadata', result)
        self.assertNotIn('PENDINGTEXT', result)

    def test_curator_sees_pending(self):
        from pipes.assistant.tools.catalog import get_catalog_item_detail
        curator = make_user('curator')
        bind(curator, self.catalog, 'Curator')
        result = get_catalog_item_detail(curator, str(self.item.pk))
        self.assertIn('PENDINGTEXT', result)
        self.assertIn('Pending version (In Curation)', result)

    def test_not_visible_item_is_not_found(self):
        from pipes.assistant.tools.catalog import get_catalog_item_detail
        private = make_catalog('Hidden', is_public=False)
        hidden = make_catalog_item(private, make_master('HiddenTool'), status='published')
        for key in ('HiddenTool', str(hidden.pk)):
            self.assertIn('not found', get_catalog_item_detail(self.user, key).lower())

    def test_unpublished_item_is_status_only(self):
        from pipes.assistant.tools.catalog import get_catalog_item_detail
        draft = make_catalog_item(self.catalog, make_master('DraftTool'), status='uncurated')
        bound = make_user('bound')
        bind(bound, self.catalog, 'Viewer')
        self.assertIn('not found', get_catalog_item_detail(self.user, str(draft.pk)).lower())
        result = get_catalog_item_detail(bound, str(draft.pk))
        self.assertIn('status only', result)
        self.assertNotIn('Pending version', result)

    def test_several_matches_are_listed(self):
        from pipes.assistant.tools.catalog import get_catalog_item_detail
        other = make_catalog('Second', is_public=True)
        make_catalog_item(other, self.entity, status='published')
        result = get_catalog_item_detail(self.user, 'ToolA')
        self.assertIn('Several catalog items match', result)


class SearchDocsToolTest(TestCase):
    def test_empty_when_no_pages(self):
        from pipes.assistant.tools.docs import search_docs
        user = User.objects.create_user(username='du', password='pass')
        result = search_docs(user, 'nonexistent topic xyz')
        self.assertIn('No', result)

    def test_restricted_page_is_excluded(self):
        from wagtail.models import Page, PageViewRestriction, Site
        from pipes.assistant.tools.docs import search_docs
        # Under the default site's root, so each page has a URL.
        root = Site.objects.get(is_default_site=True).root_page
        public = root.add_child(instance=Page(title='Zebra public guide', slug='zebra-public'))
        private = root.add_child(instance=Page(title='Zebra private guide', slug='zebra-private'))
        PageViewRestriction.objects.create(
            page=private, restriction_type=PageViewRestriction.LOGIN)
        from wagtail.search.backends import get_search_backend
        backend = get_search_backend()
        backend.add_bulk(Page, [public, private])
        user = User.objects.create_user(username='du2', password='pass')
        result = search_docs(user, 'Zebra')
        self.assertNotIn('Zebra private guide', result)
        self.assertIn('Zebra public guide', result)


class SearchConfigRecordsToolTest(_Base):
    def setUp(self):
        super().setUp()
        self.project = make_entity('default', 'project', 'Config Project', self.user)
        bind_user(self.user, self.project)

    def _cfg(self, name, anchor=None, **kwargs):
        return ConfigRecord.objects.create(
            family='default', name=name, status='DRAFT', format='TOML', anchor=anchor, **kwargs)

    def test_returns_config_the_user_is_bound_to(self):
        from pipes.assistant.tools.config import search_config_records
        cfg = self._cfg('my-config', self.project)
        bind_user_config(self.user, cfg)
        result = search_config_records(self.user, 'my-config')
        self.assertIn('my-config', result)
        self.assertIn('Draft', result)
        self.assertIn('Config Project', result)

    def test_group_binding_gives_access(self):
        from pipes.assistant.tools.config import search_config_records
        cfg = self._cfg('group-config')
        bind_via_group(self.user, cfg)
        self.assertIn('group-config', search_config_records(self.user, ''))

    def test_project_access_alone_does_not_expose_config(self):
        """The project binding does not grant its anchored configs; the record's own binding does."""
        from pipes.assistant.tools.config import search_config_records
        self._cfg('anchored-config', self.project)
        self.assertIn('No', search_config_records(self.user, 'anchored-config'))

    def test_excludes_inaccessible_config(self):
        from pipes.assistant.tools.config import search_config_records
        other_project = make_entity('default', 'project', 'Other Project')
        self._cfg('other-config', other_project)
        self.assertIn('No', search_config_records(self.other, 'other-config'))

    def test_anchor_name_hidden_without_access_to_anchor(self):
        from pipes.assistant.tools.config import search_config_records
        secret_project = make_entity('default', 'project', 'SecretAnchor')
        cfg = self._cfg('shared-config', secret_project)
        bind_user_config(self.user, cfg)
        result = search_config_records(self.user, 'shared-config')
        self.assertIn('shared-config', result)
        self.assertNotIn('SecretAnchor', result)

    def test_superuser_sees_all(self):
        from pipes.assistant.tools.config import search_config_records
        self._cfg('any-config')
        su = User.objects.create_superuser(username='su', password='pass')
        self.assertIn('any-config', search_config_records(su, ''))

    def test_inactive_superuser_and_anonymous_see_nothing(self):
        from pipes.assistant.tools.config import search_config_records
        self._cfg('any-config')
        su = User.objects.create_superuser(username='su', password='pass', is_active=False)
        self.assertIn('No', search_config_records(su, ''))
        self.assertIn('No', search_config_records(AnonymousUser(), ''))

    def test_link_opens_for_user(self):
        from pipes.assistant.tools.config import search_config_records
        cfg = self._cfg('openable', self.project)
        bind_user_config(self.user, cfg)
        self.client.force_login(self.user)
        (url,) = hrefs(search_config_records(self.user, 'openable'))
        self.assertEqual(self.client.get(url).status_code, 200)


def bind_user_config(user, cfg):
    ct = ContentType.objects.get_for_model(ConfigRecord)
    role = make_role('Viewer', 1)
    UserResourceBinding.objects.create(user=user, content_type=ct, object_id=cfg.pk, role=role)
