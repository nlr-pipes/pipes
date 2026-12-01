from pipes.family.common.policies import BaseUpdatePolicy
from pipes.family.contrib.default.policies.ProjectUpdatePolicy import ProjectUpdatePolicy
from pipes.family.contrib.default.policies.ProjectRunUpdatePolicy import ProjectRunUpdatePolicy
from pipes.family.contrib.default.policies.ModelUpdatePolicy import ModelUpdatePolicy
from pipes.family.contrib.default.policies.ModelRunUpdatePolicy import ModelRunUpdatePolicy
from pipes.family.contrib.default.policies.DatasetUpdatePolicy import DatasetUpdatePolicy
from pipes.family.contrib.default.policies.TaskUpdatePolicy import TaskUpdatePolicy
from pipes.family.contrib.default.policies.TeamUpdatePolicy import TeamUpdatePolicy

KIND_POLICY_MAP = {
    'project':     ProjectUpdatePolicy,
    'project_run': ProjectRunUpdatePolicy,
    'model':       ModelUpdatePolicy,
    'model_run':   ModelRunUpdatePolicy,
    'dataset':     DatasetUpdatePolicy,
    'task':        TaskUpdatePolicy,
    'team':        TeamUpdatePolicy,
}


class DefaultUpdatePolicy:
    def get_policy_for_kind(self, kind: str) -> BaseUpdatePolicy:
        cls = KIND_POLICY_MAP.get(kind)
        return cls() if cls else BaseUpdatePolicy()
