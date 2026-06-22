from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.schemas.model_run import ModelRunSchemaV1

__all__ = ['ModelRunValidator']


class ModelRunValidator(BaseValidator):
    SCHEMA_CLASS = ModelRunSchemaV1
