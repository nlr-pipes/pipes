
from pipes.base.validator import BaseValidator

from .schemas import ModelSchema


class ModelValidator(BaseValidator):
    SCHEMA_CLASS = ModelSchema

