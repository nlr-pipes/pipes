from unittest import mock

from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.test import RequestFactory, TestCase

from pipes.domain.helpers.entity_create import create_entity_from_metadata
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.domain.views.EntityCreateBaseView import EntityCreateBaseView

User = get_user_model()


def make_project(family='default'):
    project = Entity.objects.create(family=family, kind='project', name='P')
    EntityVersion.objects.create(entity=project, version=1, metadata={'name': 'P'}, is_current=True)
    return project


class CreateEntityFromMetadataTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='u', password='pass')
        self.project = make_project(family='ifac')
        self.meta = {'name': 'Alpha', 'description': 'd', 'members': []}

    def create(self):
        return create_entity_from_metadata('team', self.project, '_contains', self.meta, self.user)

    def test_creates_the_entity_with_family_from_parent_and_name_from_metadata(self):
        team = self.create()
        self.assertEqual(
            (team.family, team.kind, team.name, team.created_by),
            ('ifac', 'team', 'Alpha', self.user),
        )

    def test_creates_version_one_as_current(self):
        team = self.create()
        version = EntityVersion.objects.get(entity=team)
        self.assertEqual(version.version, 1)
        self.assertEqual(version.schema_version, 'v1')
        self.assertTrue(version.is_current)
        self.assertEqual(version.metadata, self.meta)
        self.assertEqual((version.created_by, version.updated_by), (self.user, self.user))

    def test_links_the_parent_to_the_entity(self):
        team = self.create()
        rel = EntityRelationship.objects.get(target=team)
        self.assertEqual((rel.source, rel.label, rel.created_by), (self.project, '_contains', self.user))
        self.assertEqual(EntityRelationship.objects.count(), 1)

    def test_a_failing_relationship_rolls_back_the_entity(self):
        with mock.patch.object(
            EntityRelationship.objects, 'create', side_effect=RuntimeError('boom')
        ):
            with self.assertRaises(RuntimeError):
                self.create()
        self.assertFalse(Entity.objects.filter(kind='team').exists())
        self.assertFalse(EntityVersion.objects.filter(metadata=self.meta).exists())


class EntityCreateBaseViewConfigTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='u', password='pass')

    def dispatch(self, view_class):
        request = RequestFactory().get('/x/')
        request.user = self.user
        return view_class.as_view()(request)

    def test_unmapped_kind_is_improperly_configured(self):
        class Bad(EntityCreateBaseView):
            kind = 'catalog_model'
            template_name = 'entity-create.html'
            parent_label = '_contains'

        with self.assertRaises(ImproperlyConfigured):
            self.dispatch(Bad)

    def test_missing_template_parent_label_or_kind_is_improperly_configured(self):
        class NoTemplate(EntityCreateBaseView):
            kind = 'team'
            parent_label = '_contains'

        class NoLabel(EntityCreateBaseView):
            kind = 'team'
            template_name = 'entity-create.html'

        class NoKind(EntityCreateBaseView):
            template_name = 'entity-create.html'
            parent_label = '_contains'

        for view_class in (NoTemplate, NoLabel, NoKind):
            with self.assertRaises(ImproperlyConfigured, msg=view_class.__name__):
                self.dispatch(view_class)
