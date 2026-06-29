from django.test import TestCase
from pipes.docs.schema_registry import build_schema_registry, get_schema_class


class SchemaRegistryTest(TestCase):

    def test_build_registry_contains_default_family(self):
        registry = build_schema_registry()
        self.assertIn('default', registry)

    def test_default_family_contains_project_schema(self):
        registry = build_schema_registry()
        names = [entry['name'] for entry in registry['default']]
        self.assertIn('ProjectSchemaV1', names)

    def test_default_family_contains_nested_models(self):
        # Milestone, Assumption, etc. are inner BaseModel subclasses in project.py
        registry = build_schema_registry()
        names = [entry['name'] for entry in registry['default']]
        self.assertIn('Milestone', names)

    def test_entries_have_required_keys(self):
        registry = build_schema_registry()
        for entry in registry['default']:
            self.assertIn('name', entry)
            self.assertIn('model', entry)
            self.assertIn('file', entry)

    def test_get_schema_class_returns_model(self):
        from pipes.family.contrib.default.schemas.project import ProjectSchemaV1
        result = get_schema_class('default', 'ProjectSchemaV1')
        self.assertIs(result, ProjectSchemaV1)

    def test_get_schema_class_returns_none_for_unknown(self):
        result = get_schema_class('default', 'DoesNotExist')
        self.assertIsNone(result)

    def test_get_schema_class_returns_none_for_unknown_family(self):
        result = get_schema_class('nofamily', 'ProjectSchemaV1')
        self.assertIsNone(result)
