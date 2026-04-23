
from pipes.base.validator import BaseValidator

from .schemas import PersonSchema

class PersonValidator(BaseValidator):
    SCHEMA_CLASS = PersonSchema
