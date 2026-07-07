from pipes.family.common.policies import BaseUpdatePolicy
from pipes.domain.impact import ImpactRow


class ModelUpdatePolicy(BaseUpdatePolicy):

    def check_as_upstream(self, entity, proposed, child, child_metadata) -> list:
        rows = []
        new_start = proposed.get('scheduled_start')
        new_end = proposed.get('scheduled_end')
        child_start = child_metadata.get('scheduled_start')
        child_end = child_metadata.get('scheduled_end')

        if new_start and child_start:
            if str(new_start)[:10] > str(child_start)[:10]:
                rows.append(ImpactRow(
                    entity_id=child.pk, entity_name=child.name, kind=child.kind,
                    direction='downstream', field='scheduled_start',
                    current_value=str(child_start)[:10], impact='warning',
                    message=f"{child.kind} start {str(child_start)[:10]} falls before proposed start {str(new_start)[:10]}.",
                ))
        if new_end and child_end:
            if str(new_end)[:10] < str(child_end)[:10]:
                rows.append(ImpactRow(
                    entity_id=child.pk, entity_name=child.name, kind=child.kind,
                    direction='downstream', field='scheduled_end',
                    current_value=str(child_end)[:10], impact='warning',
                    message=f"{child.kind} end {str(child_end)[:10]} falls after proposed end {str(new_end)[:10]}.",
                ))
        return rows

    def check_as_downstream(self, entity, entity_metadata, parent, proposed) -> list:
        rows = []
        parent_meta = parent.current_version.metadata if parent.current_version else {}
        parent_start = parent_meta.get('scheduled_start')
        parent_end = parent_meta.get('scheduled_end')
        model_start = proposed.get('scheduled_start')
        model_end = proposed.get('scheduled_end')

        if parent_start and model_start:
            if str(model_start)[:10] < str(parent_start)[:10]:
                rows.append(ImpactRow(
                    entity_id=entity.pk, entity_name=entity.name, kind=entity.kind,
                    direction='upstream', field='scheduled_start',
                    current_value=str(model_start)[:10], impact='warning',
                    message=f"Proposed start {str(model_start)[:10]} falls before parent {parent.kind} start {str(parent_start)[:10]}.",
                ))
        if parent_end and model_end:
            if str(model_end)[:10] > str(parent_end)[:10]:
                rows.append(ImpactRow(
                    entity_id=entity.pk, entity_name=entity.name, kind=entity.kind,
                    direction='upstream', field='scheduled_end',
                    current_value=str(model_end)[:10], impact='warning',
                    message=f"Proposed end {str(model_end)[:10]} falls after parent {parent.kind} end {str(parent_end)[:10]}.",
                ))
        return rows
