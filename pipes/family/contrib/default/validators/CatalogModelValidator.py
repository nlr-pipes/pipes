from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.schemas.catalog_model import CatalogModelSchema


class CatalogModelValidator(BaseValidator):
    SCHEMA_CLASS = CatalogModelSchema
