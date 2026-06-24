from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.schemas.catalog_dataset import CatalogDatasetSchema


class CatalogDatasetValidator(BaseValidator):
    SCHEMA_CLASS = CatalogDatasetSchema
