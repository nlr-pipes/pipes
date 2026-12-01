from pipes.domain.impact import ImpactRow
from pipes.domain.models import Entity
from pipes.family.common.policies import DATASET_LISTS, BaseUpdatePolicy, added_names


class TaskUpdatePolicy(BaseUpdatePolicy):
    """Graph rule of a task. The task's own rows come from the field-rules engine
    (`field_rules/task.py`); this policy adds one warning per newly listed name the task's model run
    does not produce. The dataset-list rule there stays silent when that is the whole change to a list
    and gives the generic row for any other part of it, so no name is reported twice."""

    def check_as_downstream(self, entity, entity_metadata, parent, proposed) -> list:
        """While In Progress, warn for each dataset name newly listed in `input_datasets` or
        `output_datasets` that is not a dataset produced by the task's model run.

        The check runs for the model run ancestor only (one query for its dataset names), and
        only when a list gained a name.
        """
        if not self.in_progress or parent.kind != 'model_run':
            return []
        added = {name: added_names(entity_metadata, proposed, name) for name in DATASET_LISTS}
        if not any(added.values()):
            return []
        known = set(
            Entity.objects.filter(
                incoming_relationships__source=parent, incoming_relationships__label='produced',
            ).values_list('name', flat=True)
        )
        return [
            ImpactRow(
                entity_id=entity.pk, entity_name=entity.name, kind=entity.kind,
                direction='upstream', field=field,
                current_value=name, impact='warning',
                message=f"Dataset '{name}' in {field} is not a dataset of model run '{parent.name}'.",
            )
            for field in DATASET_LISTS
            for name in added[field]
            if name not in known
        ]

