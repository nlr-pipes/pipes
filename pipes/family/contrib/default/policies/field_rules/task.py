"""Task field types (ADR 0038 §2) and exceptions (ADR 0038 §4, task rows).

A task's stage follows its `status` (ADR 0037 §2) and the rules read the stage before a submit.
Named exceptions: `status` (allowed at every stage), `completion_date` (`info` until the task is
Complete, then `conflict`) and `input_datasets` / `output_datasets` (Structural by stage, except that
a dataset name newly listed that its model run does not produce gets one `TaskUpdatePolicy` warning). The other
Key fields (`assignee`, `steps`, `source_code`, `input_parameters`, `output_values`) follow their
type by stage; `name`, `description`, `label`, `notes` and `logs` are Non-structural. The scheduled
dates belong to the shared date rule (ADR 0038 §5).
"""
from pipes.domain.helpers.stage import COMPLETE, IN_PROGRESS, STAGE_LABELS
from pipes.domain.impact import ImpactRow
from pipes.domain.utils import upstream
from pipes.family.common.policies import DATASET_LISTS, added_names, list_names
from pipes.family.contrib.default.policies.field_rules import (
    FieldType, complete_allowed, impact_row, type_rows,
)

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


def completion_date_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`completion_date`: no range rule. `info` while the task is Planning or In Progress, `conflict`
    when it is Complete (it records when the task finished, so it changes only after a reopen)."""
    old = current.get(field)
    if stage == COMPLETE:
        return [impact_row(
            entity, field, old, 'conflict',
            f'{field} is a Structural field: it records when the task finished. It cannot change '
            f'while the {ctx.kind_label(entity)} is Complete. Reopen it first.',
        )]
    return [impact_row(
        entity, field, old, 'info',
        f'{field} records when the task finished and has no date range. The {ctx.kind_label(entity)} '
        f'is {STAGE_LABELS[stage]}, so the change is listed for your information.',
    )]


def dataset_list_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`input_datasets` / `output_datasets`: Structural by stage (the generic row).

    In Progress, a name newly listed that a model run above the task does not produce gets its own
    `warning` from `TaskUpdatePolicy` (one per name). When that is the whole change to the list, this
    rule adds nothing; when the list also drops, reorders or gains another name, this rule still gives
    the generic row for it, so a real change is never silent and an unknown name is never reported twice.
    """
    if stage == IN_PROGRESS:
        added = added_names(current, proposed, field)
        unknown = {n for n in added if any(n not in produced for produced in ctx.run_dataset_names)}
        if unknown:
            rest = [n for n in list_names(proposed.get(field)) if n not in unknown]
            if rest == list_names(current.get(field)):
                return []
    return type_rows(entity, stage, field, current, ctx)


RULES = {
    'status': status_rule,
    'completion_date': completion_date_rule,
    **{name: dataset_list_rule for name in DATASET_LISTS},
}
