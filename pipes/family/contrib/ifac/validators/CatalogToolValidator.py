from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.ifac.schemas.catalog_tool import ToolSchema


class CatalogToolValidator(BaseValidator):
    SCHEMA_CLASS = ToolSchema
    