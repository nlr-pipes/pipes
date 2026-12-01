from pipes.domain.helpers.stage import IN_PROGRESS
from pipes.domain.impact import FieldUpdatePolicy, ImpactRow

# The task fields that list dataset names (shared by the task and dataset policies).
DATASET_LISTS = ('input_datasets', 'output_datasets')


def list_names(value) -> list:
    """The string items of a stored list; anything that is not a list gives no names."""
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def added_names(current: dict, proposed: dict, field: str) -> list:
    """Names in the `field` list of `proposed` that the `current` list does not have, once each, in order."""
    before = list_names(current.get(field))
    return [name for name in dict.fromkeys(list_names(proposed.get(field))) if name not in before]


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

    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        return []

    def check_as_downstream(self, entity, entity_metadata, parent, proposed) -> list:
        return []
