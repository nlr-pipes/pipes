
from pipes.common.validator import BaseValidator

from .schemas import DatasetSchema


class DatasetValidator(BaseValidator):
    SCHEMA_CLASS = DatasetSchema
