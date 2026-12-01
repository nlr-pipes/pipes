from pipes.domain.impact import ImpactRow
from pipes.domain.models import Entity
from pipes.family.common.policies import BaseUpdatePolicy

DATASET_LISTS = ('input_datasets', 'output_datasets')


class TaskUpdatePolicy(BaseUpdatePolicy):

    def check_as_downstream(self, entity, entity_metadata, parent, proposed) -> list:
        """While In Progress, warn for each dataset name newly listed in `input_datasets` or
        `output_datasets` that is not a dataset produced by the task's model run.

        The check runs for the model run ancestor only (one query for its dataset names), and
        only when a list gained a name.
        """
        if not self.in_progress or parent.kind != 'model_run':
            return []
        added = {
            name: [n for n in _names(proposed.get(name)) if n not in _names(entity_metadata.get(name))]
            for name in DATASET_LISTS
        }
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


def _names(value) -> list:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []
