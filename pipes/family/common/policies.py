from pipes.domain.impact import FieldUpdatePolicy, ImpactRow


class BaseUpdatePolicy(FieldUpdatePolicy):
    """No-op base. Per-kind policies override only the methods they need.

    `stage` is the entity's stage (`planning`, `in_progress` or `complete`), set by the
    analyzer before the policy is called.
    """

    stage: str = 'planning'

    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        return []

    def check_as_downstream(self, entity, entity_metadata, parent, proposed) -> list:
        return []
