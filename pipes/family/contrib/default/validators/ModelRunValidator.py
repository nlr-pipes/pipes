from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.schemas.model_run import ModelRunSchema

__all__ = ['ModelRunValidator']


class ModelRunValidator(BaseValidator):
    SCHEMA_CLASS = ModelRunSchema
