from pipes.family.common.policies import BaseUpdatePolicy


class ProjectUpdatePolicy(BaseUpdatePolicy):
    """The project has no graph rule of its own; its date rows come from the shared date rule
    (`pipes/family/common/date_range.py`), called by the field-rules engine."""
