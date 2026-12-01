from pipes.domain.helpers.stage import IN_PROGRESS
from pipes.domain.impact import FieldUpdatePolicy, ImpactRow

# The task fields that list dataset names (shared by the task and dataset policies).
DATASET_LISTS = ('input_datasets', 'output_datasets')


def list_names(value) -> list:
    """The string items of a stored list; anything that is not a list gives no names."""
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


class BaseUpdatePolicy(FieldUpdatePolicy):
    """No-op base. Per-kind policies override only the methods they need.

    `stage` is the entity's stage (`planning`, `in_progress` or `complete`), set by the
    analyzer before the policy is called.
    """

    stage: str = 'planning'

    @property
    def in_progress(self) -> bool:
        """True while the changed entity is In Progress, the only stage the stage rules fire in."""
        return self.stage == IN_PROGRESS

    def current_metadata(self, entity) -> dict:
        """The entity's stored metadata, read once per policy instance (the analyzer calls
        `check_as_upstream` once per descendant)."""
        cache = self.__dict__.setdefault('_current_metadata', {})
        if entity.pk not in cache:
            version = entity.current_version
            cache[entity.pk] = version.metadata if version else {}
        return cache[entity.pk]

    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        return []

    def check_as_downstream(self, entity, entity_metadata, parent, proposed) -> list:
        return []
