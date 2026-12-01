"""Model field types (ADR 0038 §2) and exceptions (ADR 0038 §4, model rows).

Named exceptions: `name` and `modeling_team` (allowed at every stage), `requirements` (lists what was
produced under the old requirements) and `expected_scenarios` / `scenario_mappings` (compared by model
scenario name, listing the datasets that still use a removed name). `assumptions` follows its type;
`display_name`, `type`, `description` and `other` are Non-structural. The date fields belong to the
shared date rule (`pipes/family/common/date_range.py`); the rename warning for project runs whose
topology names the model is a graph rule of `ModelUpdatePolicy`.
"""
import json

from pipes.domain.helpers.stage import COMPLETE, IN_PROGRESS, PLANNING, STAGE_LABELS
from pipes.family.contrib.default.policies.field_rules import (
    BY_STAGE, FieldType, complete_allowed, impact_row, listed, type_rows,
)

S = FieldType.STRUCTURAL
K = FieldType.KEY
N = FieldType.NON_STRUCTURAL

TYPES = {
    'name': K,
    'display_name': N,
    'type': N,
    'description': N,
    'modeling_team': K,
    'assumptions': K,
    'requirements': S,
    'scheduled_start': S,
    'scheduled_end': S,
    'expected_scenarios': S,
    'scenario_mappings': S,
    'other': N,
}


def _stage_tail(stage: str) -> str:
    """The closing sentence of a Structural row: what the stage means for the change."""
    label = STAGE_LABELS[stage]
    if stage == COMPLETE:
        return f'The model is {label}, so this cannot change. Reopen it first.'
    if stage == IN_PROGRESS:
        return f'The model is {label}, so review this change with the team before applying it.'
    return f'The model is {label}, so the change is listed for your information.'


def _under(ctx, kind: str) -> list:
    """Names of the `kind` entities below the model (hierarchy descendants), sorted."""
    return sorted(e.name for e in ctx.descendants if e.kind == kind)


# --- name ----------------------------------------------------------------------------------------

@complete_allowed
def name_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`name` changes at every stage as `info`.

    A project run whose topology names the old model gets its own warning from `ModelUpdatePolicy`.
    """
    message = 'name is a Key Non-structural field; the model can be renamed at any stage.'
    return [impact_row(entity, field, current.get('name'), 'info', message)]


# --- modeling_team -------------------------------------------------------------------------------

@complete_allowed
def modeling_team_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`modeling_team` changes at every stage: `info` in Planning, `warning` after, listing the model's tasks."""
    label = STAGE_LABELS[stage]
    if stage != PLANNING:
        tasks = _under(ctx, 'task')
        affected = (
            f'Tasks under the model: {listed(tasks)}; their assignees may need updating.'
            if tasks else 'No task lies under the model.'
        )
        return [impact_row(
            entity, field, current.get('modeling_team'), 'warning',
            f'modeling_team is a Key Non-structural field; the model is {label}. {affected}',
        )]
    return [impact_row(
        entity, field, current.get('modeling_team'), 'info',
        f'modeling_team is a Key Non-structural field; the model is {label}, so the change is '
        f'listed for your information.',
    )]


# --- requirements --------------------------------------------------------------------------------

def requirements_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`requirements`: Structural by stage; In Progress lists what ran under the old requirements."""
    impact = BY_STAGE[stage]
    message = f'requirements is a Structural field. {_stage_tail(stage)}'
    if stage == IN_PROGRESS:
        runs, datasets, tasks = _under(ctx, 'model_run'), _under(ctx, 'dataset'), _under(ctx, 'task')
        if runs:
            produced = '; '.join(
                f'{title}: {listed(names)}'
                for title, names in (('Model runs', runs), ('Datasets', datasets), ('Tasks', tasks))
                if names
            )
            message += (
                f' These were produced under the old requirements (nothing is flagged invalid). {produced}.'
            )
        else:
            message += ' No model run lies under the model.'
    return [impact_row(entity, field, current.get('requirements'), impact, message)]


# --- expected_scenarios and scenario_mappings ----------------------------------------------------

def _expected_names(value):
    """Model scenario names of `expected_scenarios`, or None when the value is not a list of names."""
    if value in (None, ''):
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return None
    return list(value)


def _mapping_names(value):
    """Model scenario names of `scenario_mappings`, or None when the value cannot be read."""
    if value in (None, ''):
        return []
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        return None
    names = []
    for item in value:
        name = item.get('model_scenario')
        if name is not None and not isinstance(name, str):
            return None
        if name:
            names.append(name)
    return names


SCENARIO_READERS = {'expected_scenarios': _expected_names, 'scenario_mappings': _mapping_names}


def _dataset_users(ctx, removed: set) -> list:
    """["dataset 'D' (scenarios: a, b)"] for the datasets below the model that list a name in `removed`."""
    users = []
    for dataset in sorted((e for e in ctx.descendants if e.kind == 'dataset'), key=lambda e: (e.name, e.pk)):
        scenarios = (ctx.dataset_metadata.get(dataset.pk) or {}).get('scenarios') or []
        used = [s for s in scenarios if isinstance(s, str) and s in removed]
        if used:
            users.append(f"dataset '{dataset.name}' (scenarios: {', '.join(used)})")
    return users


def _same_items(old, new) -> bool:
    """True when the two lists hold the same items (each as JSON), whatever their order."""
    def key(value):
        return sorted(json.dumps(item, sort_keys=True, default=str) for item in value or [])

    return key(old) == key(new)


def scenario_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`expected_scenarios` / `scenario_mappings`, compared as model scenario names.

    A rename is a removal plus an addition. The row is Structural by stage (Planning `info`, In Progress
    `warning`, Complete `conflict`); outside Complete it lists the datasets below the model whose
    `scenarios` still use a removed name that the other field no longer keeps either. A change that adds or
    removes no name is the generic Structural row (a mapping edit, a duplicate), except a pure reorder,
    which is no change.
    """
    read = SCENARIO_READERS[field]
    old_names, new_names = read(current.get(field)), read(proposed.get(field))
    if old_names is None or new_names is None:
        return type_rows(entity, stage, field, current, ctx)
    old_set, new_set = set(old_names), set(new_names)
    removed = [n for n in dict.fromkeys(old_names) if n not in new_set]
    added = [n for n in dict.fromkeys(new_names) if n not in old_set]
    if not removed and not added:
        # No name came or went: a reorder is no change, anything else (a mapping edit, a duplicate) is graded.
        if _same_items(current.get(field), proposed.get(field)):
            return []
        return type_rows(entity, stage, field, current, ctx)
    parts = []
    if removed:
        parts.append('Model scenario ' + listed([f"'{n}'" for n in removed]) + ' is removed')
    if added:
        parts.append('Model scenario ' + listed([f"'{n}'" for n in added]) + ' is added')
    message = f'{field} is a Structural field. {"; ".join(parts)} (a rename removes the old name and adds the new one).'
    if stage != COMPLETE and removed:
        other = next(n for n in SCENARIO_READERS if n != field)
        kept = set(SCENARIO_READERS[other](proposed.get(other)) or [])
        gone = [n for n in removed if n not in kept]
        still = [n for n in removed if n in kept]
        users = _dataset_users(ctx, set(gone)) if gone else []
        if still and gone:
            # A removal that mixes both cases names each scenario and where it stands.
            def are(names):
                return 'are' if len(names) > 1 else 'is'

            gone_text = listed([f"'{n}'" for n in gone])
            still_text = listed([f"'{n}'" for n in still])
            message += (
                f' {gone_text} {are(gone)} gone from both fields; '
                f'{still_text} {are(still)} still kept by {other}.'
            )
            message += (
                f' Datasets still using {gone_text}: {listed(users)}.' if users
                else f' No dataset of the model uses {gone_text}.'
            )
        else:
            if users:
                message += f' Datasets still using a removed scenario: {listed(users)}.'
            elif gone:
                message += ' No dataset of the model uses a removed scenario.'
            if still:
                message += f' The name{"s are" if len(still) > 1 else " is"} still kept by {other}.'
    message += f' {_stage_tail(stage)}'
    return [impact_row(entity, field, current.get(field), BY_STAGE[stage], message)]


RULES = {
    'name': name_rule,
    'modeling_team': modeling_team_rule,
    'requirements': requirements_rule,
    'expected_scenarios': scenario_rule,
    'scenario_mappings': scenario_rule,
}
