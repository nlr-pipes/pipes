"""Project field types (ADR 0038 §2) and exceptions (ADR 0038 §4, project rows).

Named exceptions: `name` and `owner` (allowed at every stage), `milestones` (compared per milestone),
`scenarios` (compared by name) and `requirements` (blocked once work has started). `assumptions` and
`sensitivities` follow their type; `title` and `description` are Non-structural. The date fields
belong to the shared date rule (`pipes/family/common/date_range.py`).
"""
import json

from pipes.domain.helpers.stage import COMPLETE, IN_PROGRESS, PLANNING, STAGE_LABELS
from pipes.family.common.date_range import date_text
from pipes.family.contrib.default.policies.field_rules import (
    BY_STAGE, FieldType, complete_allowed, complete_partly_allowed, impact_row as _row,
    listed as _listed, type_rows,
)

S = FieldType.STRUCTURAL
K = FieldType.KEY
N = FieldType.NON_STRUCTURAL

TYPES = {
    'name': K,
    'title': N,
    'description': N,
    'owner': K,
    'assumptions': K,
    'requirements': S,
    'scenarios': S,
    'sensitivities': K,
    'milestones': K,
    'scheduled_start': S,
    'scheduled_end': S,
}

# --- name, owner ---------------------------------------------------------------------------------

@complete_allowed
def name_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`name` changes at every stage as `info`; the row says how many entities lie under the project."""
    count = len(ctx.descendants)
    if count == 0:
        below = 'No other entity lies under the project.'
    else:
        below = f'{count} {"entity" if count == 1 else "entities"} under the project keep their link to it.'
    message = f'name is a Key Non-structural field; the project can be renamed at any stage. {below}'
    return [_row(entity, field, current.get('name'), 'info', message)]


@complete_allowed
def owner_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`owner` changes at every stage as `info`."""
    message = 'owner is a Key Non-structural field; the owner can change at any stage.'
    return [_row(entity, field, current.get('owner'), 'info', message)]


# --- milestones ----------------------------------------------------------------------------------

def _milestones(value):
    """`value` as a list of milestone dicts with distinct string names, or None when it is not one."""
    if value in (None, ''):
        return []
    if not isinstance(value, list):
        return None
    names = set()
    for item in value:
        if not isinstance(item, dict) or not isinstance(item.get('name'), str) or item['name'] in names:
            return None
        names.add(item['name'])
    return value


def _signature(milestone: dict) -> tuple:
    """What counts as the content of a milestone: name, description and the date as date text."""
    return (milestone['name'], milestone.get('description') or '', date_text(milestone.get('date')))


# The milestone keys that may change while the project is Complete.
COMPLETE_MILESTONE_KEYS = ('name', 'description')


def _fixed_part(milestones: list) -> list:
    """The sorted exact content of `milestones` outside the keys that may change at Complete
    (the date as stored, every other key), so the order of the milestones does not matter."""
    return sorted(
        json.dumps({k: v for k, v in m.items() if k not in COMPLETE_MILESTONE_KEYS}, sort_keys=True, default=str)
        for m in milestones
    )


def _milestone_changes(old: list, new: list) -> list:
    """The changes from `old` to `new` as (kind, old milestone, new milestone) triples.

    Milestones are matched by name: `edited` has the same name with another description or date. A
    removed and an added milestone with the same date are one `renamed` milestone (the name is the key,
    so a rename is otherwise a removal plus an addition; matches with the same description are paired first
    across all removals, then the rest by position); the rest are `removed` and
    `added`. A pure reorder is no change.
    """
    old_by, new_by = {m['name']: m for m in old}, {m['name']: m for m in new}
    edited = [('edited', m, new_by[n]) for n, m in old_by.items()
              if n in new_by and _signature(m) != _signature(new_by[n])]
    removed = [m for n, m in old_by.items() if n not in new_by]
    added = [m for n, m in new_by.items() if n not in old_by]
    renamed = []

    def pair(same_description: bool):
        for gone in list(removed):
            day = date_text(gone.get('date'))
            for match in added:
                if not day or date_text(match.get('date')) != day:
                    continue
                if same_description and (match.get('description') or '') != (gone.get('description') or ''):
                    continue
                removed.remove(gone)
                added.remove(match)
                renamed.append(('renamed', gone, match))
                break

    # Exact-description matches across all removals first, then the rest by position, so the result
    # does not depend on the order of the additions.
    pair(same_description=True)
    pair(same_description=False)
    return (
        edited + renamed + [('removed', m, None) for m in removed] + [('added', None, m) for m in added]
    )


def _describe(kind: str, old, new) -> str:
    if kind == 'added':
        return f"milestone '{new['name']}' ({date_text(new.get('date')) or 'no date'}) is added"
    if kind == 'removed':
        return f"milestone '{old['name']}' ({date_text(old.get('date')) or 'no date'}) is removed"
    if kind == 'renamed':
        return f"milestone '{old['name']}' is renamed to '{new['name']}'"
    parts = []
    if date_text(old.get('date')) != date_text(new.get('date')):
        parts.append(
            f"its date moves from {date_text(old.get('date')) or 'none'} to {date_text(new.get('date')) or 'none'}"
        )
    if (old.get('description') or '') != (new.get('description') or ''):
        parts.append('its description changes')
    return f"milestone '{old['name']}' changes: {' and '.join(parts)}"


def _other_milestones(proposed_list: list, this) -> str:
    others = [
        f"{m['name']} ({date_text(m.get('date')) or 'no date'})"
        for m in proposed_list if this is None or m['name'] != this['name']
    ]
    if not others:
        return 'The project has no other milestone.'
    return f'Other milestones: {_listed(others)}.'


@complete_partly_allowed('only the name and description of a milestone')
def milestones_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`milestones`, compared per milestone (by name).

    Complete: a name or description change is `info`; a date change, an added or a removed milestone,
    and any other difference in a milestone (an extra key, the date text as written) is a `conflict`. In Progress: changing or removing a milestone whose old date is before `ctx.today`
    is a `warning`, any other change `info`. Planning: `info`, and the message lists the other
    milestones. A list that cannot be compared per milestone is judged by the field's type.
    """
    old, new = _milestones(current.get('milestones')), _milestones(proposed.get('milestones'))
    if old is None or new is None:
        return type_rows(entity, stage, field, current, ctx)
    today = ctx.today.isoformat()
    rows = []
    for kind, was, now in _milestone_changes(old, new):
        what = _describe(kind, was, now)
        if stage == COMPLETE:
            if kind == 'renamed' or (kind == 'edited' and date_text(was.get('date')) == date_text(now.get('date'))):
                impact = 'info'
                message = f'{what}. A milestone name or description can change while the project is Complete.'
            else:
                impact = 'conflict'
                message = (
                    f'{what}. The project is Complete: a milestone date cannot change and milestones '
                    f'cannot be added or removed. Reopen the project first.'
                )
        elif stage == IN_PROGRESS:
            started = bool(was) and bool(date_text(was.get('date'))) and date_text(was.get('date')) < today
            impact = 'warning' if started else 'info'
            message = (
                f'{what}. Its date is already past, so review this change with the team before applying it.'
                if started else f'{what}.'
            )
        else:
            impact = 'info'
            message = f'{what}. {_other_milestones(new, now)}'
        rows.append(_row(entity, field, was, impact, message))
    if stage == COMPLETE and _fixed_part(old) != _fixed_part(new) and 'conflict' not in {r.impact for r in rows}:
        rows.append(_row(
            entity, field, current.get('milestones'), 'conflict',
            'A milestone differs in more than its name and description (its date as written or another '
            'key). The project is Complete: a milestone date and the other keys cannot change. '
            'Reopen the project first.',
        ))
    return rows


# --- scenarios -----------------------------------------------------------------------------------

def _scenario_names(value):
    """Scenario names of a project's `scenarios` (objects with a name, or plain names), or None."""
    if value in (None, ''):
        return []
    if not isinstance(value, list):
        return None
    names = []
    for item in value:
        if isinstance(item, dict) and isinstance(item.get('name'), str):
            names.append(item['name'])
        elif isinstance(item, str):
            names.append(item)
        else:
            return None
    return names


def _scenario_users(ctx) -> dict:
    """{scenario name: ["project run 'R' (scenarios)", "model 'M' (scenario_mappings: a, b)"]} below the project.

    One metadata fetch (`ctx.descendant_metadata`, shared with the date rule) covers every run and model.
    """
    users = {}
    for entity in ctx.dated_descendants:
        metadata = ctx.descendant_metadata.get(entity.pk) or {}
        if entity.kind == 'project_run':
            for name in metadata.get('scenarios') or []:
                if isinstance(name, str):
                    users.setdefault(name, []).append(f"project run '{entity.name}' (scenarios)")
        elif entity.kind == 'model':
            mapped = {}
            for mapping in metadata.get('scenario_mappings') or []:
                if not isinstance(mapping, dict):
                    continue
                for name in mapping.get('project_scenarios') or []:
                    if isinstance(name, str):
                        mapped.setdefault(name, []).append(str(mapping.get('model_scenario') or '(unnamed)'))
            for name, model_scenarios in mapped.items():
                users.setdefault(name, []).append(
                    f"model '{entity.name}' (scenario_mappings: {', '.join(model_scenarios)})"
                )
    return users


def _retained(value, names: set) -> dict:
    """{name: [scenarios of that name]} for the scenarios of `value` named in `names`.

    A map, so the order of the scenarios does not matter (a reorder is no change).
    """
    kept = {}
    for item in value:
        name = item.get('name') if isinstance(item, dict) else item
        if name in names:
            kept.setdefault(name, []).append(item)
    return kept


def scenarios_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`scenarios`, compared as names (a rename is a removal plus an addition).

    An added name and a removed name are `info` (Planning), `warning` (In Progress) or `conflict`
    (Complete); a removal row lists the project runs and models below that still use the name.
    A description edit on a kept name is the generic Structural row of the stage; a reorder is no change.
    """
    old_names, new_names = _scenario_names(current.get('scenarios')), _scenario_names(proposed.get('scenarios'))
    if old_names is None or new_names is None:
        return type_rows(entity, stage, field, current, ctx)
    impact = BY_STAGE[stage]
    label = STAGE_LABELS[stage]
    old_set, new_set = set(old_names), set(new_names)
    added = [n for n in dict.fromkeys(new_names) if n not in old_set]
    removed = [n for n in dict.fromkeys(old_names) if n not in new_set]
    reopen = ' Reopen the project first.' if stage == COMPLETE else ''
    rows = []
    users_by_name = _scenario_users(ctx) if removed else {}
    for name in removed:
        users = users_by_name.get(name, [])
        used = (
            f'Still used by: {_listed(users)}.' if users else 'No project run or model uses it.'
        )
        rows.append(_row(
            entity, field, name, impact,
            f"Scenario '{name}' is removed (a rename removes the old name and adds the new one). "
            f'The project is {label}. {used}{reopen}',
        ))
    for name in added:
        rows.append(_row(
            entity, field, None, impact,
            f"Scenario '{name}' is added. The project is {label}.{reopen}",
        ))
    kept = old_set & new_set
    if _retained(current.get('scenarios') or [], kept) != _retained(proposed.get('scenarios') or [], kept):
        rows.extend(type_rows(entity, stage, field, current, ctx))
    return rows


# --- requirements --------------------------------------------------------------------------------

def requirements_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`requirements`: `info` in Planning; a `conflict` once work has started or the project is Complete."""
    if stage == PLANNING:
        impact = 'info'
        message = 'requirements is a Structural field. The project is Planning, so the change is listed for your information.'
    elif stage == IN_PROGRESS:
        impact = 'conflict'
        message = (
            'requirements cannot change because work has started: a project run below it is In Progress '
            'or Complete. To change the requirements, create a new project.'
        )
    else:
        impact = 'conflict'
        message = (
            'requirements cannot change while the project is Complete. '
            'To change the requirements, create a new project.'
        )
    return [_row(entity, field, current.get('requirements'), impact, message)]


RULES = {
    'name': name_rule,
    'owner': owner_rule,
    'milestones': milestones_rule,
    'scenarios': scenarios_rule,
    'requirements': requirements_rule,
}
