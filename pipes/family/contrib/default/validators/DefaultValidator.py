from datetime import datetime
from typing import Any, Dict, List, Optional

from pipes.family.contrib.default.validators.ProjectValidator import ProjectValidator
from pipes.family.contrib.default.validators.ProjectRunValidator import ProjectRunValidator
from pipes.family.contrib.default.validators.ModelValidator import ModelValidator
from pipes.family.contrib.default.validators.ModelRunValidator import ModelRunValidator
from pipes.family.contrib.default.validators.DatasetValidator import DatasetValidator
from pipes.family.contrib.default.validators.TaskValidator import TaskValidator
from pipes.family.contrib.default.validators.TeamValidator import TeamValidator
from pipes.family.contrib.default.validators.CatalogModelValidator import CatalogModelValidator
from pipes.family.contrib.default.validators.CatalogDatasetValidator import CatalogDatasetValidator


class DefaultValidator:

    # Maps a standalone catalog kind to the sub-validator that validates it.
    # Each sub-validator's SCHEMA_CLASS is the single source of truth for that
    # kind's fields — used by family.utils.get_catalog_schema_class() so detail
    # pages can render metadata schema-driven instead of hardcoding field names.
    CATALOG_KIND_VALIDATORS = {
        'catalog_model': CatalogModelValidator,
        'catalog_dataset': CatalogDatasetValidator,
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

    def _validate_project_kind(self) -> bool:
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

    def _validate_project_run_kind(self) -> bool:
        project_meta = self.context.get('project')
        if not project_meta:
            self.errors.append("Project context is required for kind='project_run' validation.")
            return False
        if not self._validate_project_runs():
            return False
        if not self._validate_model_dates_within_run():
            return False
        if not self._validate_run_dates_within_project_meta(project_meta):
            return False
        return True

    def _validate_model_kind(self) -> bool:
        project_run_meta = self.context.get('project_run')
        if not project_run_meta:
            self.errors.append("Project run context is required for kind='model' validation.")
            return False
        models_data = self.data.get('models', [])
        for model_data in models_data:
            mv = ModelValidator(
                model_data,
                context={'project_run': project_run_meta},
            )
            if not mv.validate():
                self.errors.extend(mv.errors)
                return False
            self.validated_data['models'].append(mv.instance)
        return True

    def _validate_model_run_kind(self) -> bool:
        model_meta = self.context.get('model')
        if not model_meta:
            self.errors.append("Model context is required for kind='model_run' validation.")
            return False
        runs_data = self.data.get('model_runs', [])
        for run_data in runs_data:
            v = ModelRunValidator(run_data)
            if not v.validate():
                self.errors.extend(v.errors)
                return False
            self.validated_data['model_runs'].append(v.instance)
        return True

    def _validate_dataset_kind(self) -> bool:
        model_run_meta = self.context.get('model_run')
        if not model_run_meta:
            self.errors.append("Model run context is required for kind='dataset' validation.")
            return False
        datasets_data = self.data.get('datasets', [])
        for dataset_data in datasets_data:
            v = DatasetValidator(dataset_data)
            if not v.validate():
                self.errors.extend(v.errors)
                return False
            self.validated_data['datasets'].append(v.instance)
        return True

    def _validate_task_kind(self) -> bool:
        dataset_meta = self.context.get('dataset')
        if not dataset_meta:
            self.errors.append("Dataset context is required for kind='task' validation.")
            return False
        tasks_data = self.data.get('tasks', [])
        for task_data in tasks_data:
            v = TaskValidator(task_data)
            if not v.validate():
                self.errors.extend(v.errors)
                return False
            self.validated_data['tasks'].append(v.instance)
        return True

    def _validate_catalog_model_kind(self) -> bool:
        items = self.data.get('catalog_models', [])
        if not items:
            self.errors.append("At least one entry is required under 'catalog_models'.")
            return False
        for item in items:
            v = CatalogModelValidator(item)
            if not v.validate():
                self.errors.extend(v.errors)
                return False
            self.validated_data['catalog_models'].append(v.instance)
        return True

    def _validate_catalog_dataset_kind(self) -> bool:
        items = self.data.get('catalog_datasets', [])
        if not items:
            self.errors.append("At least one entry is required under 'catalog_datasets'.")
            return False
        for item in items:
            v = CatalogDatasetValidator(item)
            if not v.validate():
                self.errors.extend(v.errors)
                return False
            self.validated_data['catalog_datasets'].append(v.instance)
        return True

    def _validate_run_dates_within_project_meta(self, project_meta: dict) -> bool:
        start_raw = project_meta.get('scheduled_start')
        end_raw = project_meta.get('scheduled_end')
        if not start_raw or not end_raw:
            return True
        if isinstance(start_raw, str):
            project_start = datetime.fromisoformat(start_raw)
        else:
            project_start = start_raw
        if isinstance(end_raw, str):
            project_end = datetime.fromisoformat(end_raw)
        else:
            project_end = end_raw
        for run in self.validated_data['project_runs']:
            if run.scheduled_start < project_start or run.scheduled_end > project_end:
                self.errors.append(
                    f"Project run '{run.name}': date range "
                    f"({run.scheduled_start.date()} – {run.scheduled_end.date()}) "
                    f"must be within project date range "
                    f"({project_start.date()} – {project_end.date()})."
                )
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
        project_context = self.validated_data.get('project') or self.context.get('project')
        for run_data in runs_data:
            run_data = dict(run_data)
            models_data = run_data.pop('models', [])
            topology_data = run_data.pop('topology', [])
            run_data['topology'] = topology_data
            v = ProjectRunValidator(run_data, context={'project': project_context})
            if not v.validate():
                self.errors.extend(v.errors)
                return False
            self.validated_data['project_runs'].append(v.instance)
            self._run_models[v.instance.name] = []
            for model_data in models_data:
                mv = ModelValidator(
                    model_data,
                    context={
                        'project': project_context,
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
