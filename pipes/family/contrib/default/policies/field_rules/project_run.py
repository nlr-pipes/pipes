"""Project run field types (ADR 0038 §2) and exceptions (ADR 0038 §4, project run rows).

Named exceptions: `name` (allowed at every stage), `requirements` and `scenarios` (Structural by stage,
listing the models of the run) and `topology` (compared per handoff). `assumptions` follows its type;
`description` is Non-structural. The date fields belong to the shared date rule
(`pipes/family/common/date_range.py`).
"""
import json

from pipes.domain.helpers.stage import COMPLETE, IN_PROGRESS, STAGE_LABELS
from pipes.family.common.date_range import DATE_FIELDS, date_text
from pipes.family.contrib.default.policies.field_rules import (
    BY_STAGE, FieldType, complete_allowed, complete_partly_allowed, impact_row, listed, type_rows,
)

S = FieldType.STRUCTURAL
K = FieldType.KEY
N = FieldType.NON_STRUCTURAL

TYPES = {
    'name': K,
    'description': N,
    'assumptions': K,
    'requirements': S,
    'scenarios': S,
    'scheduled_start': S,
    'scheduled_end': S,
    'topology': S,
}


def _stage_tail(stage: str) -> str:
    """The closing sentence of a Structural row: what the stage means for the change."""
    label = STAGE_LABELS[stage]
    if stage == COMPLETE:
        return f'The project run is {label}, so this cannot change. Reopen it first.'
    if stage == IN_PROGRESS:
        return f'The project run is {label}, so review this change with the team before applying it.'
    return f'The project run is {label}, so the change is listed for your information.'


def _plural(count: int, word: str) -> str:
    return f'{count} {word}' if count == 1 else f'{count} {word}s'


def _models(ctx) -> list:
    """The models under the run (hierarchy descendants), sorted by name."""
    return sorted((e for e in ctx.descendants if e.kind == 'model'), key=lambda e: (e.name, e.pk))


# --- name ----------------------------------------------------------------------------------------

@complete_allowed
def name_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`name` changes at every stage as `info`; the row says how many models and tasks lie under the run."""
    models = sum(1 for e in ctx.descendants if e.kind == 'model')
    tasks = sum(1 for e in ctx.descendants if e.kind == 'task')
    if models == 0 and tasks == 0:
        below = 'No model or task lies under the project run.'
    else:
        below = (
            f'{_plural(models, "model")} and {_plural(tasks, "task")} under the project run '
            f'keep their link to it.'
        )
    message = f'name is a Key Non-structural field; the project run can be renamed at any stage. {below}'
    return [impact_row(entity, field, current.get('name'), 'info', message)]


# --- requirements --------------------------------------------------------------------------------

def requirements_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`requirements`: Structural by stage; the row lists the models of the run as affected."""
    models = [m.name for m in _models(ctx)]
    affected = f'Models of the run: {listed(models)}.' if models else 'No model lies under the run.'
    message = f'requirements is a Structural field. {affected} {_stage_tail(stage)}'
    return [impact_row(entity, field, current.get('requirements'), BY_STAGE[stage], message)]


# --- scenarios -----------------------------------------------------------------------------------

def _scenario_names(value):
    """Scenario names of a run's `scenarios` (plain names), or None when the value is not a list of names."""
    if value in (None, ''):
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return None
    return list(value)


def _scenario_users(ctx) -> dict:
    """{scenario name: ["model 'M' (scenario_mappings: a, b)"]} for the models of the run.

    The stored metadata comes from `ctx.descendant_metadata` (one fetch shared with the date rule).
    """
    users = {}
    for entity in ctx.dated_descendants:
        if entity.kind != 'model':
            continue
        mapped = {}
        for mapping in (ctx.descendant_metadata.get(entity.pk) or {}).get('scenario_mappings') or []:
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


def scenarios_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`scenarios`, compared as names (a rename is a removal plus an addition).

    An added name and a removed name are `info` (Planning), `warning` (In Progress) or `conflict`
    (Complete); a removal row lists the models of the run whose `scenario_mappings` still use the name.
    A duplicate added or dropped is the generic Structural row of the stage; a reorder is no change.
    """
    old_names, new_names = _scenario_names(current.get('scenarios')), _scenario_names(proposed.get('scenarios'))
    if old_names is None or new_names is None:
        return type_rows(entity, stage, field, current, ctx)
    impact = BY_STAGE[stage]
    label = STAGE_LABELS[stage]
    old_set, new_set = set(old_names), set(new_names)
    added = [n for n in dict.fromkeys(new_names) if n not in old_set]
    removed = [n for n in dict.fromkeys(old_names) if n not in new_set]
    reopen = ' Reopen the project run first.' if stage == COMPLETE else ''
    users_by_name = _scenario_users(ctx) if removed else {}
    rows = []
    for name in removed:
        users = users_by_name.get(name, [])
        used = f'Still used by: {listed(users)}.' if users else 'No model of the run uses it.'
        rows.append(impact_row(
            entity, field, name, impact,
            f"Scenario '{name}' is removed (a rename removes the old name and adds the new one). "
            f'The project run is {label}. {used}{reopen}',
        ))
    for name in added:
        rows.append(impact_row(
            entity, field, None, impact,
            f"Scenario '{name}' is added. The project run is {label}.{reopen}",
        ))
    kept = old_set & new_set
    if sorted(n for n in old_names if n in kept) != sorted(n for n in new_names if n in kept):
        rows.extend(type_rows(entity, stage, field, current, ctx))
    return rows


# --- topology ------------------------------------------------------------------------------------

def _topology(value):
    """`value` as {(from_model, to_model): [handoff dicts]} in order, or None when it cannot be compared.

    Entries with the same pair are one pair (their handoffs follow each other). A missing value is empty.
    """
    if value in (None, ''):
        return {}
    if not isinstance(value, list):
        return None
    pairs = {}
    for item in value:
        if not isinstance(item, dict):
            return None
        source, target, handoffs = item.get('from_model'), item.get('to_model'), item.get('handoffs') or []
        if not isinstance(source, str) or not isinstance(target, str) or not isinstance(handoffs, list):
            return None
        if not all(isinstance(h, dict) for h in handoffs):
            return None
        pairs.setdefault((source, target), []).extend(handoffs)
    return pairs


def _date_of(handoff, name) -> str:
    return date_text((handoff or {}).get(name))


def _handoff_key(handoff) -> tuple:
    """What makes two handoffs the same one: description, both dates (as date text) and notes."""
    return (
        handoff.get('description') or '', _date_of(handoff, 'scheduled_start'),
        _date_of(handoff, 'scheduled_end'), handoff.get('notes') or '',
    )


def _match_handoffs(before: list, after: list) -> tuple:
    """Match the handoffs of one pair: (new index -> old index, added new indexes, removed old indexes).

    Identical handoffs match first, wherever they stand, so inserting or deleting one handoff does not
    shift the others. The rest match by position among themselves; what is left is added or removed.
    """
    free = list(range(len(before)))
    matched = {}
    for j, now in enumerate(after):
        for i in free:
            if _handoff_key(before[i]) == _handoff_key(now):
                matched[j] = i
                free.remove(i)
                break
    rest = [j for j in range(len(after)) if j not in matched]
    matched.update(zip(rest, free))
    return matched, rest[len(free):], free[len(rest):]


def _topology_changes(old: dict, new: dict) -> list:
    """The Structural changes from `old` to `new` as (text, old value, dates to check) tuples.

    The third item lists the (handoff label, date field, date) triples to check against the run's range:
    every date of an added handoff, the changed dates of a handoff whose dates moved. A change to `description` or
    `notes` alone is not listed.
    """
    changes = []
    for (source, target), handoffs in new.items():
        where = f'from {source} to {target}'
        if (source, target) not in old:
            dates = [
                (f'handoff {i + 1} {where}', n, _date_of(h, n))
                for i, h in enumerate(handoffs) for n in DATE_FIELDS
            ]
            changes.append((
                f'topology: handoff link {where} is added ({_plural(len(handoffs), "handoff")})',
                f'{source} -> {target}', dates,
            ))
            continue
        before = old[(source, target)]
        matched, added, removed = _match_handoffs(before, handoffs)
        for index, now in enumerate(handoffs):
            if index in added:
                changes.append((
                    f'topology: handoff {index + 1} {where} is added',
                    None, [(f'handoff {index + 1} {where}', n, _date_of(now, n)) for n in DATE_FIELDS],
                ))
                continue
            was = before[matched[index]]
            moved = [n for n in DATE_FIELDS if _date_of(was, n) != _date_of(now, n)]
            if moved:
                text = ' and '.join(
                    f'{n} moves from {_date_of(was, n) or "none"} to {_date_of(now, n) or "none"}'
                    for n in moved
                )
                changes.append((
                    f'topology: handoff {index + 1} {where}: {text}', was,
                    [(f'handoff {index + 1} {where}', n, _date_of(now, n)) for n in moved],
                ))
        for index in removed:
            changes.append((f'topology: handoff {index + 1} {where} is removed', before[index], []))
    for (source, target), handoffs in old.items():
        if (source, target) not in new:
            changes.append((
                f'topology: handoff link from {source} to {target} is removed '
                f'({_plural(len(handoffs), "handoff")})',
                f'{source} -> {target}', [],
            ))
    return changes


# The handoff keys that may change while the project run is Complete.
COMPLETE_HANDOFF_KEYS = ('description', 'notes')


def _fixed_part(value) -> list:
    """The sorted exact content of a `topology` list outside the handoff `description` and `notes`:
    per entry its pair, its other keys and its handoffs (as stored, sorted), so the order of the
    entries and of the handoffs inside an entry does not matter. Entries are not merged, so an extra
    empty entry for an existing pair counts."""
    def dump(obj):
        return json.dumps(obj, sort_keys=True, default=str)

    fixed = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict):
            fixed.append(dump(item))
            continue
        handoffs = item.get('handoffs') or []
        kept = sorted(
            dump({k: v for k, v in h.items() if k not in COMPLETE_HANDOFF_KEYS}) if isinstance(h, dict) else dump(h)
            for h in handoffs
        ) if isinstance(handoffs, list) else dump(handoffs)
        fixed.append(dump({**{k: v for k, v in item.items() if k != 'handoffs'}, 'handoffs': kept}))
    return sorted(fixed)


def _run_range(current, proposed) -> tuple:
    """The (start, end) date text of the run after the change (the stored date when the proposal has none)."""
    def bound(name):
        return date_text(proposed.get(name) if name in proposed else current.get(name))

    return bound('scheduled_start'), bound('scheduled_end')


@complete_partly_allowed('only the description and notes of a handoff')
def topology_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`topology`, compared per handoff (keyed by `from_model`/`to_model`; inside a pair identical handoffs match
    first, the rest by position).

    Adding, removing or re-pointing an entry, adding or removing a handoff and changing a handoff date
    are Structural: `info` (Planning), `warning` (In Progress), `conflict` (Complete). A change to a
    handoff `description` or `notes` alone gives no row, so it stays allowed while the run is Complete.
    At Complete every other difference, including an extra key or a date written differently, is a
    `conflict` too. A changed handoff date outside the run's own date range adds one row per date (Planning `info`,
    In Progress `warning`; ADR 0038 §5, upward rule).
    """
    old, new = _topology(current.get('topology')), _topology(proposed.get('topology'))
    if old is None or new is None:
        return type_rows(entity, stage, field, current, ctx)
    impact = BY_STAGE[stage]
    start, end = _run_range(current, proposed)
    rows = []
    for text, was, dates in _topology_changes(old, new):
        rows.append(impact_row(entity, field, was, impact, f'{text}. {_stage_tail(stage)}'))
        if stage == COMPLETE:
            continue
        for label, name, day in dates:
            if not day or not ((start and day < start) or (end and day > end)):
                continue
            rows.append(impact_row(
                entity, field, day, impact,
                f'topology: {label} {name} {day} falls outside the project run range '
                f'{start or "open"} to {end or "open"}. The project run is {STAGE_LABELS[stage]}; '
                + ('review it with the team before applying.' if stage == IN_PROGRESS
                   else 'listed for your information.'),
            ))
    if stage == COMPLETE and 'conflict' not in {r.impact for r in rows} \
            and _fixed_part(current.get('topology')) != _fixed_part(proposed.get('topology')):
        rows.append(impact_row(
            entity, field, current.get('topology'), 'conflict',
            'topology: an entry or handoff differs in more than the handoff description and notes '
            '(another key, a date as written, or an extra entry). '
            'The project run is Complete, so this cannot change. Reopen it first.',
        ))
    return rows


RULES = {
    'name': name_rule,
    'requirements': requirements_rule,
    'scenarios': scenarios_rule,
    'topology': topology_rule,
}
