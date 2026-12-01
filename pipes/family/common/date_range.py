"""The shared date rule (ADR 0038 §5): the one place that decides every date row.

`date_impacts` is called by the field-rules engine for `scheduled_start` and `scheduled_end` of a
project, project run, model and task; no policy compares dates itself. Only project runs, models and
tasks carry dates below or above another entity; model runs and datasets have none.

- Narrowing downward: end moved earlier, a descendant that ends after the new end gets a row by its
  stage (Planning `info`, In Progress `warning`, Complete `conflict`); start moved later, a descendant
  that starts before the new start gets `conflict` when In Progress or Complete, `info` when Planning.
- Extending (end later, start earlier, or a bound removed): the entity's own `info` row, no
  per-descendant row.
- Upward: a project run, model or task whose new date falls outside the range of an ancestor that
  carries dates gets one row per offending ancestor (Planning `info`, In Progress `warning`).
- A Complete entity conflicts on any date change.

A row is produced only for a date the proposal changes, so an edit of another field never repeats an
old clash. Dates compare as `YYYY-MM-DD` text (`date_text`).
"""
from pipes.domain.helpers.stage import COMPLETE, IN_PROGRESS, PLANNING, STAGE_LABELS
from pipes.domain.impact import ImpactRow

DATE_FIELDS = ('scheduled_start', 'scheduled_end')

# Kinds whose dates the rule decides, and the kinds that carry dates below or above another entity.
DATE_RULE_KINDS = ('project', 'project_run', 'model', 'task')
DATED_DESCENDANT_KINDS = ('project_run', 'model', 'task')
DATED_ANCESTOR_KINDS = ('project', 'project_run', 'model')

# Severity of a descendant row by the descendant's stage: (end moved earlier, start moved later).
DOWNWARD_END = {PLANNING: 'info', IN_PROGRESS: 'warning', COMPLETE: 'conflict'}
DOWNWARD_START = {PLANNING: 'info', IN_PROGRESS: 'conflict', COMPLETE: 'conflict'}
# Severity of an upward row by the stage of the entity whose date changes.
UPWARD = {PLANNING: 'info', IN_PROGRESS: 'warning'}


def date_text(value) -> str:
    """The `YYYY-MM-DD` part of a stored date or timestamp, or '' when there is no value."""
    return str(value)[:10] if value else ''


def changed_dates(current: dict, proposed: dict) -> set:
    """The names among `scheduled_start`/`scheduled_end` whose date differs between the two."""
    return {
        name for name in DATE_FIELDS
        if date_text(current.get(name)) != date_text(proposed.get(name))
    }


def date_impacts(entity, stage, current, proposed, ctx) -> list:
    """`ImpactRow`s for the date change from `current` to `proposed` metadata of `entity`.

    `stage` is the stage of `entity` before the change. Descendants, their stages and metadata and the
    dated ancestors come from `ctx` (loaded once, set-based), so the query count does not depend on how
    many entities lie below. No date changed: no rows.
    """
    if stage == COMPLETE:
        return _complete_rows(entity, current, proposed, ctx)
    rows = []
    for name in sorted(changed_dates(current, proposed)):
        old, new = date_text(current.get(name)), date_text(proposed.get(name))
        field_rows = []
        if _narrows(name, old, new):
            field_rows.extend(_downward_rows(entity, name, new, ctx))
        field_rows.extend(_upward_rows(entity, stage, name, new, ctx))
        rows.extend(field_rows or [_own_row(entity, stage, name, current, old, new, ctx)])
    return rows


def _narrows(name, old, new) -> bool:
    """True when the new date makes the range smaller: a bound added, or the end earlier / start later.

    A bound removed, the end later or the start earlier extends the range.
    """
    if not new:
        return False
    if not old:
        return True
    return new < old if name == 'scheduled_end' else new > old


def _complete_rows(entity, current, proposed, ctx) -> list:
    """A Complete entity: every changed date (raw comparison, as the engine) is a `conflict`."""
    label = ctx.kind_label(entity)
    return [
        ImpactRow(
            entity_id=entity.pk, entity_name=entity.name, kind=entity.kind,
            direction='upstream', field=name, current_value=current.get(name),
            impact='conflict',
            message=(
                f'{name} is a Structural field. It cannot change while the {label} is Complete. '
                f'Reopen it first.'
            ),
        )
        for name in sorted(DATE_FIELDS)
        if current.get(name) != proposed.get(name)
    ]


def _downward_rows(entity, name, new, ctx) -> list:
    """Rows for the descendants whose date falls outside the narrowed range, by descendant stage."""
    if entity.kind == 'task':
        return []  # a task has nothing below it: skip loading the hierarchy
    rows = []
    for child in ctx.dated_descendants:
        child_date = date_text(ctx.descendant_metadata.get(child.pk, {}).get(name))
        if not child_date:
            continue
        stage = ctx.descendant_stages.get(child.pk, PLANNING)
        if name == 'scheduled_end' and child_date > new:
            impact = DOWNWARD_END[stage]
            text = f'{child.kind} end {child_date} falls after proposed end {new}.'
            advice = f'Keep the end at or after {child_date}, or change the {child.kind} first.'
        elif name == 'scheduled_start' and child_date < new:
            impact = DOWNWARD_START[stage]
            text = f'{child.kind} start {child_date} falls before proposed start {new}.'
            advice = f'Keep the start at or before {child_date}, or change the {child.kind} first.'
        else:
            continue
        rows.append(ImpactRow(
            entity_id=child.pk, entity_name=child.name, kind=child.kind,
            direction='downstream', field=name, current_value=child_date, impact=impact,
            message=_stage_message(text, child.kind, stage, impact, advice),
        ))
    return rows


def _stage_message(text, kind, stage, impact, advice) -> str:
    label = STAGE_LABELS[stage]
    if impact == 'conflict':
        return f'{text} The {kind} is {label}, so its dates cannot follow the change. {advice}'
    if impact == 'warning':
        return f'{text} The {kind} is {label}; review its dates with the team before applying.'
    return f'{text} The {kind} is {label}; listed for your information.'


def _upward_rows(entity, stage, name, new, ctx) -> list:
    """One row per ancestor that carries dates and whose range the new date falls outside of."""
    if entity.kind == 'project' or not new:
        return []
    impact = UPWARD.get(stage)
    if impact is None:
        return []
    rows = []
    for parent in ctx.dated_ancestors:
        parent_date = date_text(ctx.ancestor_metadata.get(parent.pk, {}).get(name))
        if not parent_date:
            continue
        if name == 'scheduled_start' and new < parent_date:
            text = f'Proposed start {new} falls before parent {parent.kind} start {parent_date}.'
        elif name == 'scheduled_end' and new > parent_date:
            text = f'Proposed end {new} falls after parent {parent.kind} end {parent_date}.'
        else:
            continue
        rows.append(ImpactRow(
            entity_id=entity.pk, entity_name=entity.name, kind=entity.kind,
            direction='upstream', field=name, current_value=new, impact=impact,
            message=_upward_message(text, entity, stage, impact),
        ))
    return rows


def _upward_message(text, entity, stage, impact) -> str:
    label = STAGE_LABELS[stage]
    if impact == 'warning':
        return f'{text} The {entity.kind} is {label}; review it with the team before applying.'
    return f'{text} The {entity.kind} is {label}; listed for your information.'


def _own_row(entity, stage, name, current, old, new, ctx) -> ImpactRow:
    """The entity's own `info` row, for a changed date that touches no descendant or ancestor."""
    label = ctx.kind_label(entity)
    if not new:
        change = f'{name} is cleared (was {old}).'
        effect = 'The range grows, so nothing below it falls outside.'
    elif not old:
        change = f'{name} is set to {new}.'
        effect = 'No date below or above it falls outside the new range.'
    elif _narrows(name, old, new):
        change = f'{name} moves from {old} to {new}.'
        effect = 'No date below or above it falls outside the new range.'
    else:
        change = f'{name} moves from {old} to {new}.'
        effect = 'The range grows, so nothing below it falls outside.'
    return ImpactRow(
        entity_id=entity.pk, entity_name=entity.name, kind=entity.kind,
        direction='upstream', field=name, current_value=current.get(name), impact='info',
        message=f'{change} The {label} is {STAGE_LABELS[stage]}. {effect}',
    )
