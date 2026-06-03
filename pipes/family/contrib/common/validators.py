from abc import ABC
from typing import List, Dict, Any, Type

from pydantic import BaseModel, ValidationError

from pipes.family.contrib.common.schemas import PersonSchema


class BaseValidator(ABC):

    CHECK_PREFIX = '_check_'
    SCHEMA_CLASS: Type[BaseModel] = None  # To be set by subclasses

    def __init__(self, data: Dict[str, Any]):
        self.data = data
        self.object: BaseModel | None = None
        self.errors: List[Dict[str, Any]] = []

        if not self.SCHEMA_CLASS:
            raise ValueError('SCHEMA_CLASS must be defined in subclasses of BaseValidator.')

    def validate(self) -> bool:
        """Run all _check_* methods to validate the data."""
        self._clear_errors()

        try:
            self.object = self.SCHEMA_CLASS(**self.data)
        except ValidationError as e:
            # Extract and format each validation error
            for error in e.errors():
                friendly_msg = self._format_schema_validation_error(error)
                self.errors.append(friendly_msg)
            return False
        except Exception as e:
            self.errors.append(f'Schema validation error: {str(e)}')
            return False

        # Run all custom checks
        for method_name in dir(self):
            if not method_name.startswith(self.CHECK_PREFIX):
                continue
            check_method = getattr(self, method_name)
            if callable(check_method):
                try:
                    check_method()
                except Exception as e:
                    self._add_error(method_name, str(e))

        return len(self.errors) == 0

    def _add_error(self, field: str, message: str):
        """Helper method to add an error message for a specific field."""
        self.errors.append({field: message})

    def _clear_errors(self):
        """Helper method to clear all errors."""
        self.errors.clear()

    def _format_schema_validation_error(self, error: dict) -> str:
        """
        Format a Pydantic validation error into a user-friendly message.

        Args:
            error: A single error dict from Pydantic's ValidationError.errors()

        Returns:
            A formatted, user-friendly error message string.
        """
        loc = " → ".join(str(x) for x in error["loc"])
        msg = error['msg']
        error_type = error.get('type', '')

        # Extract context if available (e.g., expected value, limits, etc.)
        ctx = error.get('ctx', {})

        # Build a readable field location
        field_name = f"Field '{loc}'"

        # Handle common error type patterns generically
        if error_type == 'missing':
            return f"{field_name} is required but was not provided"

        if '_type' in error_type:
            # Handle type errors: string_type, int_type, bool_type, etc.
            expected_type = error_type.replace('_type', '')
            return f"{field_name} must be of type '{expected_type}'"

        if error_type.startswith('string_'):
            # Handle string constraints: string_too_short, string_too_long, string_pattern_mismatch
            constraint = error_type.replace('string_', '').replace('_', ' ')
            return f"{field_name}: String validation failed - {constraint} ({msg})"

        if any(keyword in error_type for keyword in ['greater', 'less', 'multiple']):
            # Handle numeric constraints
            return f"{field_name}: Numeric constraint failed - {msg}"

        if 'parsing' in error_type or 'invalid' in error_type:
            # Handle parsing errors: url_parsing, uuid_parsing, datetime_parsing, json_invalid
            data_type = error_type.replace('_parsing', '').replace('_invalid', '').upper()
            return f"{field_name}: Invalid {data_type} format - {msg}"

        if error_type == 'enum':
            # Handle enum errors - show allowed values if available
            allowed = ctx.get('expected', 'see schema')
            return f"{field_name}: Value must be one of {allowed}"

        if error_type == 'literal_error':
            expected = ctx.get('expected', 'see schema')
            return f"{field_name}: Must be exactly {expected}"

        # Default fallback: use the original message with field name
        return f"{field_name}: {msg}"


class PersonValidator(BaseValidator):
    SCHEMA_CLASS = PersonSchema
