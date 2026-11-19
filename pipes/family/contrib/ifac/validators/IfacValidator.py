from datetime import datetime
from typing import Any, Dict, List, Optional

from pipes.family.contrib.default.validators.DefaultValidator import DefaultValidator
from pipes.family.contrib.ifac.validators.CatalogToolValidator import CatalogToolValidator
from pipes.family.contrib.ifac.validators.CatalogDatasetValidator import CatalogDatasetValidator
from pipes.family.contrib.ifac.collection_views import extract_catalog_data_example_row


class IfacValidator(DefaultValidator):

    # Overrides DefaultValidator.CATALOG_KIND_VALIDATORS: ifac validates the
    # same two catalog kinds against its own, stricter schemas.
    CATALOG_KIND_VALIDATORS = {
        'catalog_model': CatalogToolValidator,
        'catalog_dataset': CatalogDatasetValidator,
    }

    # Registers this family's `build_row` callback for each
    # `pipes_collection_view` marker name; resolved by
    # `pipes/family/utils.py:get_collection_view_extractor` so view code
    # never hardcodes "ifac".
    COLLECTION_VIEW_EXTRACTORS = {
        'catalog_data_examples': extract_catalog_data_example_row,
    }

    def __init__(self, data: Dict[str, Any], kind: str, context: Optional[Dict[str, Any]] = None):
        self.data = data
        self.kind = kind
        self.context = context or {}
        self.errors: List[str] = []
        self.operation_mode: str = 'update' if data.get('project_id') else 'create'
        self.validated_data: Dict[str, Any] = {
            'project':         None,
            'project_runs':    [],
            'models':          [],
            'model_runs':      [],
            'datasets':        [],
            'tasks':           [],
            'teams':           [],
            'catalog_models':  [],
            'catalog_datasets': [],
        }
        self._run_models: Dict[str, list] = {}

    def validate(self) -> bool:
        self.errors.clear()

        if self.kind == 'project':
            return self._validate_project_kind()
        elif self.kind == 'project_run':
            return self._validate_project_run_kind()
        elif self.kind == 'model':
            return self._validate_model_kind()
        elif self.kind == 'model_run':
            return self._validate_model_run_kind()
        elif self.kind == 'dataset':
            return self._validate_dataset_kind()
        elif self.kind == 'task':
            return self._validate_task_kind()
        elif self.kind == 'catalog_model':
            return self._validate_catalog_model_kind()
        elif self.kind == 'catalog_dataset':
            return self._validate_catalog_dataset_kind()
        else:
            self.errors.append(f"Unsupported kind '{self.kind}' for default family.")
            return False

    def _validate_catalog_model_kind(self) -> bool:
            items = self.data.get('tools', self.data.get('catalog_models', []))
            if not items:
                items = [self.data.get('Tool', self.data.get('tool', {}))]
                if not items[0]:
                    self.errors.append("At least one entry is required, either under a 'tools' or 'catalog_models' list or a 'Tool' object.")
                    return False
            for item in items:
                v = CatalogToolValidator(item)
                if not v.validate():
                    self.errors.extend(v.errors)
                    return False
                self.validated_data['catalog_models'].append(v.instance)
            return True
    
    def _validate_catalog_dataset_kind(self) -> bool:
        items = self.data.get('datasets', self.data.get('catalog_datasets', []))
        if not items:
            items = [self.data.get('Dataset', self.data.get('dataset', {}))]
            if not items[0]:
                self.errors.append("At least one entry is required, either under a 'datasets' or 'catalog_datasets' list or a 'Dataset' object .")
                return False
        for item in items:
            v = CatalogDatasetValidator(item)
            if not v.validate():
                self.errors.extend(v.errors)
                return False
            self.validated_data['catalog_datasets'].append(v.instance)
        return True


