from pipes.family.common.policies import BaseUpdatePolicy


class ProjectRunUpdatePolicy(BaseUpdatePolicy):
    """The project run has no graph rule of its own; its date rows come from the shared date rule
    (`pipes/family/common/date_range.py`), called by the field-rules engine."""
