from pipes.domain.impact import ImpactRow
from pipes.family.common.policies import BaseUpdatePolicy

DATASET_LISTS = ('input_datasets', 'output_datasets')


class DatasetUpdatePolicy(BaseUpdatePolicy):

    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        """While In Progress, warn each task that lists the dataset by its old name when the
        dataset is renamed (a task refers to datasets by name)."""
        if not self.in_progress or child.kind != 'task':
            return []
        old_name = self.current_metadata(entity).get('name') or entity.name
        new_name = proposed.get('name')
        if not new_name or new_name == old_name:
            return []
        lists = [name for name in DATASET_LISTS if old_name in (child_metadata.get(name) or [])]
        if not lists:
            return []
        return [ImpactRow(
            entity_id=child.pk, entity_name=child.name, kind=child.kind,
            direction='downstream', field=lists[0],
            current_value=old_name, impact='warning',
            message=(
                f"Task '{child.name}' lists this dataset ('{old_name}') in {' and '.join(lists)}; "
                f"renaming the dataset leaves that entry unmatched."
            ),
        )]
