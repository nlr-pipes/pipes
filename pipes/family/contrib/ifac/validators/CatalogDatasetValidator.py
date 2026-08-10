from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.ifac.schemas.catalog_dataset import CatalogDatasetSchema


class CatalogDatasetValidator(BaseValidator):
    SCHEMA_CLASS = CatalogDatasetSchema
