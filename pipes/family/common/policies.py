from pipes.domain.impact import FieldUpdatePolicy, ImpactRow


class BaseUpdatePolicy(FieldUpdatePolicy):
    """No-op base. Per-kind policies override only the methods they need."""

    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        return []

    def check_as_downstream(self, entity, entity_metadata, parent, proposed) -> list:
        return []
