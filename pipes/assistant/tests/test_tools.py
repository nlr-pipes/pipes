from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase

from pipes.access.models import (
    AccessGroup, AccessRole, GroupMembership,
    GroupResourceBinding, UserResourceBinding,
)
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.models import Family


def make_role(name, level):
    role, _ = AccessRole.objects.get_or_create(name=name, defaults={'level': level})
    return role


def make_entity(family, kind, name, user=None):
    e = Entity.objects.create(family=family, kind=kind, name=name, created_by=user)
    EntityVersion.objects.create(
        entity=e, version=1, is_current=True,
        metadata={'name': name, 'title': name + ' title'},
    )
    return e


def bind_user(user, entity):
    ct = ContentType.objects.get_for_model(Entity)
    role = make_role('Viewer', 1)
    UserResourceBinding.objects.create(user=user, content_type=ct, object_id=entity.pk, role=role)


class SearchProjectsToolTest(TestCase):
    def setUp(self):
        Family.objects.get_or_create(name='default', defaults={'display_name': 'Default'})
        self.user = User.objects.create_user(username='u1', password='pass')
        self.other = User.objects.create_user(username='u2', password='pass')
        self.project = make_entity('default', 'project', 'Alpha Project', self.user)

    def test_returns_accessible_project(self):
        from pipes.assistant.tools.project import search_projects
        bind_user(self.user, self.project)
        result = search_projects(self.user, 'Alpha')
        self.assertIn('Alpha Project', result)

    def test_excludes_inaccessible_project(self):
        from pipes.assistant.tools.project import search_projects
        result = search_projects(self.user, '')
        self.assertNotIn('Alpha Project', result)

    def test_superuser_sees_all(self):
        from pipes.assistant.tools.project import search_projects
        su = User.objects.create_superuser(username='su', password='pass')
        result = search_projects(su, '')
        self.assertIn('Alpha Project', result)


class GetProjectDetailToolTest(TestCase):
    def setUp(self):
        Family.objects.get_or_create(name='default', defaults={'display_name': 'Default'})
        self.user = User.objects.create_user(username='u1', password='pass')
        self.project = make_entity('default', 'project', 'Beta Project', self.user)
        bind_user(self.user, self.project)

    def test_returns_project_detail(self):
        from pipes.assistant.tools.project import get_project_detail
        result = get_project_detail(self.user, 'Beta Project')
        self.assertIn('Beta Project', result)

    def test_returns_not_found_for_inaccessible(self):
        from pipes.assistant.tools.project import get_project_detail
        other = User.objects.create_user(username='u2', password='pass')
        result = get_project_detail(other, 'Beta Project')
        self.assertIn('not found', result.lower())

    def test_includes_run_count(self):
        from pipes.assistant.tools.project import get_project_detail
        run = make_entity('default', 'project_run', 'Run 1', self.user)
        EntityRelationship.objects.create(source=self.project, target=run, label='runs')
        result = get_project_detail(self.user, 'Beta Project')
        self.assertIn('Run 1', result)


from pipes.catalog.tests.factories import make_catalog, make_catalog_item, make_master


class SearchCatalogToolTest(TestCase):
    def setUp(self):
        Family.objects.get_or_create(name='default', defaults={'display_name': 'Default'})
        self.user = User.objects.create_user(username='cu', password='pass')
        self.entity = make_master('ToolA')
        self.catalog = make_catalog('Main', is_public=True)
        self.item = make_catalog_item(
            self.catalog, self.entity, status='version_curated', approved_public=True)

    def test_search_catalog_returns_live_copies_with_catalog_name(self):
        from pipes.assistant.tools.catalog import search_catalog
        result = search_catalog(self.user, 'ToolA', kind='catalog_model')
        self.assertIn('ToolA', result)
        self.assertIn('Main', result)
        self.assertIn(f'/catalog/models/{self.item.pk}/', result)

    def test_search_catalog_never_returns_pending_text(self):
        from pipes.assistant.tools.catalog import search_catalog
        live = dict(self.item.live_metadata)
        pending = dict(live, name='SecretPending', description='pendingonlytext')
        self.item.pending_metadata = pending
        self.item.status = 'curation_required'
        self.item.save()
        self.assertIn('ToolA', search_catalog(self.user, 'ToolA'))
        self.assertNotIn('SecretPending', search_catalog(self.user, ''))
        self.assertIn('No', search_catalog(self.user, 'pendingonlytext'))

    def test_empty_when_no_results(self):
        from pipes.assistant.tools.catalog import search_catalog
        result = search_catalog(self.user, 'NoSuchTool', kind='catalog_model')
        self.assertIn('No', result)


class SearchDocsToolTest(TestCase):
    def test_empty_when_no_pages(self):
        from pipes.assistant.tools.docs import search_docs
        user = User.objects.create_user(username='du', password='pass')
        result = search_docs(user, 'nonexistent topic xyz')
        self.assertIn('No', result)


class SearchConfigRecordsToolTest(TestCase):
    def setUp(self):
        Family.objects.get_or_create(name='default', defaults={'display_name': 'Default'})
        self.user = User.objects.create_user(username='cr_user', password='pass')
        self.project = make_entity('default', 'project', 'Config Project', self.user)
        bind_user(self.user, self.project)

    def test_returns_accessible_config(self):
        from pipes.assistant.tools.config import search_config_records
        from pipes.config.models import ConfigRecord
        cfg = ConfigRecord.objects.create(
            family='default', name='my-config',
            status='DRAFT', format='TOML', anchor=self.project,
        )
        result = search_config_records(self.user, 'my-config')
        self.assertIn('my-config', result)

    def test_excludes_inaccessible_config(self):
        from pipes.assistant.tools.config import search_config_records
        from pipes.config.models import ConfigRecord
        other_project = make_entity('default', 'project', 'Other Project')
        ConfigRecord.objects.create(
            family='default', name='other-config',
            status='DRAFT', format='TOML', anchor=other_project,
        )
        other_user = User.objects.create_user(username='nobody', password='pass')
        result = search_config_records(other_user, 'other-config')
        self.assertIn('No', result)
