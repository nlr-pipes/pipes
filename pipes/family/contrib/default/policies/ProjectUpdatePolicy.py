from pipes.family.common.policies import BaseUpdatePolicy
from pipes.domain.impact import ImpactRow


class ProjectUpdatePolicy(BaseUpdatePolicy):

    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        rows = []
        new_start = proposed.get('scheduled_start')
        new_end = proposed.get('scheduled_end')
        child_start = child_metadata.get('scheduled_start')
        child_end = child_metadata.get('scheduled_end')

        if new_start and child_start:
            # Normalize: take first 10 chars for YYYY-MM-DD comparison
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
