from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.ifac.schemas.catalog_tool import ToolSchema


class CatalogToolValidator(BaseValidator):
    SCHEMA_CLASS = ToolSchema

    def _validate_authors_required(self):
        if not self.instance.authors:
            self._add_error('authors', 'At least one author is required.')
