from typing import Any, Dict, List

from pipes.family.contrib.default.validators.ProjectValidator import ProjectValidator
from pipes.family.contrib.default.validators.ProjectRunValidator import ProjectRunValidator
from pipes.family.contrib.default.validators.ModelValidator import ModelValidator
from pipes.family.contrib.default.validators.TeamValidator import TeamValidator


class DefaultValidator:

    def __init__(self, data: Dict[str, Any], kind: str):
        self.data = data
        self.kind = kind
        self.errors: List[str] = []
        self.operation_mode: str = 'update' if data.get('project_id') else 'create'
        self.validated_data: Dict[str, Any] = {
            'project':      None,
            'project_runs': [],
            'models':       [],
            'teams':        [],
        }
        self._run_models: Dict[str, list] = {}

        # Backward-compatible attributes
        self.project_id: str = data.get('project_id') or ''
        self.is_append_mode: bool = bool(data.get('project_id'))

    @property
    def project(self):
        return self.validated_data['project']

    def validate(self) -> bool:
        self.errors.clear()

        if self.kind != 'project':
            self.errors.append(f"Unsupported kind '{self.kind}' for default family.")
            return False

        if not self._validate_project():
            return False
        if not self._validate_project_runs():
            return False
        if not self._validate_teams():
            return False
        if not self._validate_run_dates_within_project():
            return False
        if not self._validate_model_dates_within_run():
            return False

        return True

    def _validate_project(self) -> bool:
        project_data = self.data.get('project')
        if not project_data:
            self.errors.append("'project' section is required.")
            return False

        v = ProjectValidator(project_data)
        if not v.validate():
            self.errors.extend(v.errors)
            return False

        self.validated_data['project'] = v.instance
        return True

    def _validate_project_runs(self) -> bool:
        runs_data = self.data.get('project_runs', [])
        for run_data in runs_data:
            run_data = dict(run_data)
            models_data = run_data.pop('models', [])
            v = ProjectRunValidator(run_data, context={'project': self.validated_data['project']})
            if not v.validate():
                self.errors.extend(v.errors)
                return False
            self.validated_data['project_runs'].append(v.instance)
            self._run_models[v.instance.name] = []

            for model_data in models_data:
                mv = ModelValidator(
                    model_data,
                    context={
                        'project': self.validated_data['project'],
                        'project_run': v.instance,
                    },
                )
                if not mv.validate():
                    self.errors.extend(mv.errors)
                    return False
                self.validated_data['models'].append(mv.instance)
                self._run_models[v.instance.name].append(mv.instance)

        return True

    def _validate_teams(self) -> bool:
        teams_data = self.data.get('teams', [])
        for team_data in teams_data:
            v = TeamValidator(team_data)
            if not v.validate():
                self.errors.extend(v.errors)
                return False
            self.validated_data['teams'].append(v.instance)
        return True

    def _validate_run_dates_within_project(self) -> bool:
        project = self.validated_data['project']
        for run in self.validated_data['project_runs']:
            if run.scheduled_start < project.scheduled_start or run.scheduled_end > project.scheduled_end:
                self.errors.append(
                    f"Project run '{run.name}': date range "
                    f"({run.scheduled_start.date()} – {run.scheduled_end.date()}) "
                    f"must be within project date range "
                    f"({project.scheduled_start.date()} – {project.scheduled_end.date()})."
                )
                return False
        return True

    def _validate_model_dates_within_run(self) -> bool:
        for run in self.validated_data['project_runs']:
            for model in self._run_models.get(run.name, []):
                if model.scheduled_start < run.scheduled_start or model.scheduled_end > run.scheduled_end:
                    self.errors.append(
                        f"Model '{model.name}': date range "
                        f"({model.scheduled_start.date()} – {model.scheduled_end.date()}) "
                        f"must be within project run '{run.name}' date range "
                        f"({run.scheduled_start.date()} – {run.scheduled_end.date()})."
                    )
                    return False
        return True
