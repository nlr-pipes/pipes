from typing import Any, Dict, List

from pipes.project.validator import ProjectValidator


class ConfigValidator(object):
    """Validator based on many sub-validators."""

    def __init__(self, data: Dict[str, Any]):
        self.data = data
        self.errors: List[Dict[str, Any]] = []

        # For convenience, we can store validated objects here
        self.project = None
        self.phases = None
        self.models = None
        self.teams = None

    def validate(self) -> bool:
        self.errors.clear()
        self._check_project()
        self._check_phases()
        self._check_models()
        self._check_teams()
        return len(self.errors) == 0

    def _check_project(self):
        """Validate project section."""
        validator = ProjectValidator(self.data)
        if not validator.validate():
            self.errors.extend(validator.errors)
            return False
        self.project = validator.object
        return True

    def _check_project_phases(self):
        """Validate project phases section."""
        pass

    def _check_models(self):
        """Validate models section."""
        pass

    def _check_teams(self):
        """Validate teams section."""
        pass
