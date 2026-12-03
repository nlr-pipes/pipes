from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.gsc.schemas.catalog_dataset import CatalogDatasetSchema


class CatalogDatasetValidator(BaseValidator):
    SCHEMA_CLASS = CatalogDatasetSchema
