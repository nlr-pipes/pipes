from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.schemas.catalog_dataset import CatalogDatasetSchema


class CatalogDatasetValidator(BaseValidator):
    SCHEMA_CLASS = CatalogDatasetSchema

    def _validate_authors_required(self):
        if not self.instance.authors:
            self._add_error('authors', 'At least one author is required.')
