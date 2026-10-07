from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.schemas.dataset import DatasetSchema

__all__ = ['DatasetValidator']


class DatasetValidator(BaseValidator):
    SCHEMA_CLASS = DatasetSchema
