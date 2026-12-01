from pipes.domain.impact import ImpactRow
from pipes.domain.models import EntityVersion
from pipes.family.common.policies import DATASET_LISTS, BaseUpdatePolicy, list_names


class DatasetUpdatePolicy(BaseUpdatePolicy):
    """Graph rules of a dataset. The dataset's own rows come from the field-rules engine
    (`field_rules/dataset.py`): the `name` rule gives the one info row on the dataset, so a rename
    lists that row plus the task warnings below, never two rows for the same thing."""

    def check_as_downstream(self, entity, entity_metadata, parent, proposed) -> list:
        """While In Progress, warn each task of the dataset's model run that lists the dataset
        by its old name when the dataset is renamed (a task refers to datasets by name).

        The check runs for the model run ancestor only, in one query: the tasks reachable from
        that model run's datasets through `used`, so a task attached below a sibling dataset is
        covered and a task is warned once. Tasks of other model runs are not covered.
        """
        if not self.in_progress or parent.kind != 'model_run':
            return []
        old_name = entity_metadata.get('name') or entity.name
        new_name = proposed.get('name')
        if not new_name or new_name == old_name:
            return []
        versions = (
            EntityVersion.objects.filter(
                is_current=True, entity__kind='task',
                entity__incoming_relationships__label='used',
                entity__incoming_relationships__source__incoming_relationships__label='produced',
                entity__incoming_relationships__source__incoming_relationships__source=parent,
            )
            .select_related('entity')
            .order_by('entity_id')
        )
        rows, seen = [], set()
        for version in versions:
            task = version.entity
            if task.pk in seen:
                continue
            seen.add(task.pk)
            lists = [name for name in DATASET_LISTS if old_name in list_names(version.metadata.get(name))]
            if not lists:
                continue
            rows.append(ImpactRow(
                entity_id=task.pk, entity_name=task.name, kind=task.kind,
                direction='downstream', field=lists[0],
                current_value=old_name, impact='warning',
                message=(
                    f"Task '{task.name}' lists this dataset ('{old_name}') in {' and '.join(lists)}; "
                    f"renaming the dataset leaves that entry unmatched."
                ),
            ))
        return rows
