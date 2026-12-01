from pipes.family.common.date_range import range_impacts
from pipes.family.common.policies import BaseUpdatePolicy


class ModelUpdatePolicy(BaseUpdatePolicy):
    """While the model is In Progress: date clashes with its tasks and its project run."""

    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        if not self.in_progress:
            return []
        return range_impacts(
            entity, proposed, child, child_metadata, 'downstream',
            current=self.current_metadata(entity),
        )

    def check_as_downstream(self, entity, entity_metadata, parent, proposed) -> list:
        if not self.in_progress:
            return []
        parent_meta = parent.current_version.metadata if parent.current_version else {}
        return range_impacts(
            entity, proposed, parent, parent_meta, 'upstream', current=entity_metadata,
        )
