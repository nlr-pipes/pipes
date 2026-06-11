from abc import ABC
from typing import List, Dict, Any, Type

from pydantic import BaseModel, ValidationError

from pipes.family.common.schemas import Person


class BaseValidator(ABC):

    VALIDATE_PREFIX = '_validate_'
    SCHEMA_CLASS: Type[BaseModel] = None

    def __init__(self, data: Dict[str, Any], context: Dict[str, Any] | None = None):
        self.data = data
        self.context = context or {}
        self.instance: BaseModel | None = None
        self.errors: List[str] = []

        if not self.SCHEMA_CLASS:
            raise ValueError('SCHEMA_CLASS must be defined in subclasses of BaseValidator.')

    def validate(self) -> bool:
        self._clear_errors()

        try:
            self.instance = self.SCHEMA_CLASS(**self.data)
        except ValidationError as e:
            for error in e.errors():
                self.errors.append(self._format_schema_validation_error(error))
            return False
        except Exception as e:
            self.errors.append(f'Schema validation error: {str(e)}')
            return False

        for method_name in sorted(dir(self)):
            if not method_name.startswith(self.VALIDATE_PREFIX):
                continue
            if method_name in ('validate',):
                continue
            check_method = getattr(self, method_name)
            if callable(check_method):
                try:
                    check_method()
                except Exception as e:
                    self._add_error(method_name, str(e))

        return len(self.errors) == 0

    def _add_error(self, field: str, message: str):
        self.errors.append(f"Field '{field}': {message}")

    def _clear_errors(self):
        self.errors.clear()

    def _format_schema_validation_error(self, error: dict) -> str:
        loc = " → ".join(str(x) for x in error["loc"])
        msg = error['msg']
        error_type = error.get('type', '')
        ctx = error.get('ctx', {})
        field_name = f"Field '{loc}'"

        if error_type == 'missing':
            return f"{field_name} is required but was not provided"
        if '_type' in error_type:
            expected_type = error_type.replace('_type', '')
            return f"{field_name} must be of type '{expected_type}'"
        if error_type.startswith('string_'):
            constraint = error_type.replace('string_', '').replace('_', ' ')
            return f"{field_name}: String validation failed - {constraint} ({msg})"
        if any(keyword in error_type for keyword in ['greater', 'less', 'multiple']):
            return f"{field_name}: Numeric constraint failed - {msg}"
        if 'parsing' in error_type or 'invalid' in error_type:
            data_type = error_type.replace('_parsing', '').replace('_invalid', '').upper()
            return f"{field_name}: Invalid {data_type} format - {msg}"
        if error_type == 'enum':
            allowed = ctx.get('expected', 'see schema')
            return f"{field_name}: Value must be one of {allowed}"
        if error_type == 'literal_error':
            expected = ctx.get('expected', 'see schema')
            return f"{field_name}: Must be exactly {expected}"

        return f"{field_name}: {msg}"


class PersonValidator(BaseValidator):
    SCHEMA_CLASS = Person
