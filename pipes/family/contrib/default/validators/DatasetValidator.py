from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.schemas.dataset import DatasetSchemaV1

__all__ = ['DatasetValidator']


class DatasetValidator(BaseValidator):
    SCHEMA_CLASS = DatasetSchemaV1
