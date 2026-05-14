from typing import Any, Dict, List, Optional

from pipes.project.validator import ProjectValidator


VALID_TYPES = ('project', 'catalog')


class ConfigValidator:

    def __init__(self, data: Dict[str, Any]):
        self.data = data
        self.errors: List[str] = []

        self.project = None
        self.project_id: Optional[str] = None
        self.is_append_mode: bool = False
        self.is_catalog: bool = False

    def validate(self) -> bool:
        self.errors.clear()
        config_type = self.data.get('type')

        if not config_type:
            self.errors.append("'type' key is required. Must be one of: project, catalog.")
            return False

        if config_type not in VALID_TYPES:
            self.errors.append(f"Invalid type '{config_type}'. Must be one of: {', '.join(VALID_TYPES)}.")
            return False

        if config_type == 'project':
            return self._validate_project()
        else:
            return self._validate_catalog()

    def _validate_project(self) -> bool:
        project_data = self.data.get('project')
        if not project_data:
            self.errors.append("'project' section is required for type 'project'.")
            return False

        project_id = self.data.get('project_id')
        if project_id:
            self.project_id = project_id
            self.is_append_mode = True

        validator = ProjectValidator(project_data)
        if not validator.validate():
            self.errors.extend(
                str(e) if not isinstance(e, str) else e
                for e in validator.errors
            )
            return False

        self.project = validator.object
        return True

    def _validate_catalog(self) -> bool:
        self.is_catalog = True
        return True
