from pipes.domain.impact import ImpactRow
from pipes.family.common.date_range import range_impacts
from pipes.family.common.policies import BaseUpdatePolicy


def _topology_names(project_run_metadata: dict) -> set:
    """Model names a project run's topology refers to (`from_model` and `to_model`)."""
    names = set()
    for entry in project_run_metadata.get('topology') or []:
        if isinstance(entry, dict):
            names.update(entry.get(key) for key in ('from_model', 'to_model'))
    names.discard(None)
    return names


class ModelUpdatePolicy(BaseUpdatePolicy):
    """While the model is In Progress: date clashes with its tasks and its project run, and a
    rename that leaves a project run's topology naming the old model."""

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
        rows = range_impacts(
            entity, proposed, parent, parent_meta, 'upstream', current=entity_metadata,
        )
        rows.extend(self._rename_rows(entity, entity_metadata, parent, parent_meta, proposed))
        return rows

    @staticmethod
    def _rename_rows(entity, entity_metadata, parent, parent_meta, proposed) -> list:
        if parent.kind != 'project_run':
            return []
        old_name = entity_metadata.get('name') or entity.name
        new_name = proposed.get('name')
        if not new_name or new_name == old_name:
            return []
        if old_name not in _topology_names(parent_meta):
            return []
        return [ImpactRow(
            entity_id=parent.pk, entity_name=parent.name, kind=parent.kind,
            direction='upstream', field='topology',
            current_value=old_name, impact='warning',
            message=(
                f"Project run '{parent.name}' names this model in its topology ('{old_name}'); "
                f"renaming the model leaves that entry unmatched."
            ),
        )]
