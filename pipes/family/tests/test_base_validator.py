from django.test import TestCase
from pydantic import BaseModel, Field
from pipes.family.common.validators import BaseValidator


class SimpleSchema(BaseModel):
    name: str = Field(min_length=1)
    value: int


class ConcreteValidator(BaseValidator):
    SCHEMA_CLASS = SimpleSchema

    def _validate_value_positive(self):
        if self.instance.value <= 0:
            self._add_error('value', 'Value must be positive.')


class BaseValidatorTest(TestCase):

    def test_validate_prefix_constant(self):
        self.assertEqual(ConcreteValidator.VALIDATE_PREFIX, '_validate_')

    def test_valid_data_passes(self):
        v = ConcreteValidator({'name': 'test', 'value': 1})
        self.assertTrue(v.validate())
        self.assertIsNotNone(v.instance)
        self.assertEqual(v.instance.name, 'test')

    def test_instance_populated_on_success(self):
        v = ConcreteValidator({'name': 'test', 'value': 5})
        v.validate()
        self.assertIsInstance(v.instance, SimpleSchema)

    def test_context_defaults_to_empty_dict(self):
        v = ConcreteValidator({'name': 'test', 'value': 1})
        self.assertEqual(v.context, {})

    def test_context_passed_in(self):
        v = ConcreteValidator({'name': 'test', 'value': 1}, context={'parent': 'x'})
        self.assertEqual(v.context['parent'], 'x')

    def test_pydantic_error_stops_validate_methods(self):
        v = ConcreteValidator({'name': '', 'value': 1})
        result = v.validate()
        self.assertFalse(result)
        self.assertGreater(len(v.errors), 0)

    def test_validate_method_adds_error(self):
        v = ConcreteValidator({'name': 'test', 'value': -1})
        result = v.validate()
        self.assertFalse(result)
        self.assertTrue(any('value' in str(e) for e in v.errors))

    def test_no_schema_class_raises(self):
        class BadValidator(BaseValidator):
            pass
        with self.assertRaises(ValueError):
            BadValidator({})
