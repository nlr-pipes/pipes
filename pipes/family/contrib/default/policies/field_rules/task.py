"""Task field types (ADR 0038 §2) and exceptions."""
from pipes.domain.impact import ImpactRow
from pipes.domain.utils import upstream
from pipes.family.contrib.default.policies.field_rules import FieldType, complete_allowed

S = FieldType.STRUCTURAL
K = FieldType.KEY
N = FieldType.NON_STRUCTURAL

TYPES = {
    'name': N,
    'label': N,
    'description': N,
    'assignee': K,
    'status': K,
    'steps': K,
    'scheduled_start': S,
    'scheduled_end': S,
    'completion_date': S,
    'source_code': K,
    'input_datasets': S,
    'input_parameters': K,
    'output_datasets': S,
    'output_values': K,
    'logs': N,
    'notes': N,
}

SUCCESS = 'SUCCESS'


def _status(value) -> str:
    return value.strip().upper() if isinstance(value, str) else ''


@complete_allowed
def status_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`status` changes at every stage, so a Complete task can be reopened.

    Leaving SUCCESS is a `warning` that lists the task's model run and dataset; any other change is `info`.
    """
    old, new = _status(current.get('status')), _status(proposed.get('status'))
    if old == SUCCESS and new != SUCCESS:
        owners = list(upstream(entity).filter(kind__in=('model_run', 'dataset')).order_by('kind', 'pk'))
        listed = ', '.join(f"{e.kind.replace('_', ' ')} '{e.name}'" for e in owners)
        impact = 'warning'
        message = (
            f'status leaves SUCCESS: the task is reopened. '
            f'{"Affected: " + listed + "." if listed else "No model run or dataset is linked to it."}'
        )
    else:
        impact = 'info'
        message = 'status is a Key Non-structural field; a task can change status at any stage.'
    return [
        ImpactRow(
            entity_id=entity.pk, entity_name=entity.name, kind=entity.kind,
            direction='upstream', field=field, current_value=current.get('status'),
            impact=impact, message=message,
        )
    ]


RULES = {'status': status_rule}
