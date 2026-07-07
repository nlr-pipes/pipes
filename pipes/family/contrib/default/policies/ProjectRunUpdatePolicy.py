from pipes.family.common.policies import BaseUpdatePolicy
from pipes.domain.impact import ImpactRow


class ProjectRunUpdatePolicy(BaseUpdatePolicy):

    def check_as_downstream(self, entity, entity_metadata, parent, proposed) -> list:
        """Check if this run's dates fit within the parent's proposed range."""
        rows = []
        # `proposed` here is the merged metadata of the entity being changed (the run itself)
        # `parent` is an upstream entity
        # Check: does proposed run start fall before parent's current start?
        parent_meta = parent.current_version.metadata if parent.current_version else {}
        parent_start = parent_meta.get('scheduled_start')
        parent_end = parent_meta.get('scheduled_end')
        run_start = proposed.get('scheduled_start')
        run_end = proposed.get('scheduled_end')

        if parent_start and run_start:
            if str(run_start)[:10] < str(parent_start)[:10]:
                rows.append(ImpactRow(
                    entity_id=entity.pk,
                    entity_name=entity.name,
                    kind=entity.kind,
                    direction='upstream',
                    field='scheduled_start',
                    current_value=str(run_start)[:10],
                    impact='warning',
                    message=(
                        f"Proposed start {str(run_start)[:10]} falls before "
                        f"parent {parent.kind} start {str(parent_start)[:10]}."
                    ),
                ))

        if parent_end and run_end:
            if str(run_end)[:10] > str(parent_end)[:10]:
                rows.append(ImpactRow(
                    entity_id=entity.pk,
                    entity_name=entity.name,
                    kind=entity.kind,
                    direction='upstream',
                    field='scheduled_end',
                    current_value=str(run_end)[:10],
                    impact='warning',
                    message=(
                        f"Proposed end {str(run_end)[:10]} falls after "
                        f"parent {parent.kind} end {str(parent_end)[:10]}."
                    ),
                ))

        return rows

    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        """Check children against proposed run range — same logic as ProjectUpdatePolicy."""
        rows = []
        new_start = proposed.get('scheduled_start')
        new_end = proposed.get('scheduled_end')
        child_start = child_metadata.get('scheduled_start')
        child_end = child_metadata.get('scheduled_end')

        if new_start and child_start:
            if str(new_start)[:10] > str(child_start)[:10]:
                rows.append(ImpactRow(
                    entity_id=child.pk,
                    entity_name=child.name,
                    kind=child.kind,
                    direction='downstream',
                    field='scheduled_start',
                    current_value=str(child_start)[:10],
                    impact='warning',
                    message=(
                        f"{child.kind} start {str(child_start)[:10]} falls before "
                        f"proposed start {str(new_start)[:10]}."
                    ),
                ))

        if new_end and child_end:
            if str(new_end)[:10] < str(child_end)[:10]:
                rows.append(ImpactRow(
                    entity_id=child.pk,
                    entity_name=child.name,
                    kind=child.kind,
                    direction='downstream',
                    field='scheduled_end',
                    current_value=str(child_end)[:10],
                    impact='warning',
                    message=(
                        f"{child.kind} end {str(child_end)[:10]} falls after "
                        f"proposed end {str(new_end)[:10]}."
                    ),
                ))

        return rows
