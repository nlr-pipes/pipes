"""Scheduled-date comparison shared by the project, project run and model update policies.

A row is produced only for a date (`scheduled_start` or `scheduled_end`) that the proposed
metadata actually changes, so an edit of another field never repeats an old clash.
"""
from pipes.domain.impact import ImpactRow

DATE_FIELDS = ('scheduled_start', 'scheduled_end')


def date_text(value) -> str:
    """The `YYYY-MM-DD` part of a stored date or timestamp, or '' when there is no value."""
    return str(value)[:10] if value else ''


def changed_dates(current: dict, proposed: dict) -> set:
    """The names among `scheduled_start`/`scheduled_end` whose date differs between the two."""
    return {
        name for name in DATE_FIELDS
        if date_text(current.get(name)) != date_text(proposed.get(name))
    }


def range_impacts(entity, proposed, other, other_metadata, direction, current=None) -> list:
    """Warnings for the date clashes between `entity`'s proposed range and `other`'s range.

    direction 'downstream': `other` is a descendant; its dates must fall inside the proposed range.
    direction 'upstream': `other` is an ancestor; the proposed range must fall inside its dates.
    `current` is the entity's stored metadata (read from its current version when omitted).
    """
    if current is None:
        version = entity.current_version
        current = version.metadata if version else {}
    changed = changed_dates(current, proposed)
    if not changed:
        return []
    if direction == 'downstream':
        return _child_rows(proposed, other, other_metadata, changed)
    return _parent_rows(entity, proposed, other, other_metadata, changed)


def _child_rows(proposed, child, child_metadata, changed) -> list:
    rows = []
    new_start = date_text(proposed.get('scheduled_start'))
    new_end = date_text(proposed.get('scheduled_end'))
    child_start = date_text(child_metadata.get('scheduled_start'))
    child_end = date_text(child_metadata.get('scheduled_end'))

    if 'scheduled_start' in changed and new_start and child_start and new_start > child_start:
        rows.append(ImpactRow(
            entity_id=child.pk, entity_name=child.name, kind=child.kind,
            direction='downstream', field='scheduled_start',
            current_value=child_start, impact='warning',
            message=f"{child.kind} start {child_start} falls before proposed start {new_start}.",
        ))
    if 'scheduled_end' in changed and new_end and child_end and new_end < child_end:
        rows.append(ImpactRow(
            entity_id=child.pk, entity_name=child.name, kind=child.kind,
            direction='downstream', field='scheduled_end',
            current_value=child_end, impact='warning',
            message=f"{child.kind} end {child_end} falls after proposed end {new_end}.",
        ))
    return rows


def _parent_rows(entity, proposed, parent, parent_metadata, changed) -> list:
    rows = []
    start = date_text(proposed.get('scheduled_start'))
    end = date_text(proposed.get('scheduled_end'))
    parent_start = date_text(parent_metadata.get('scheduled_start'))
    parent_end = date_text(parent_metadata.get('scheduled_end'))

    if 'scheduled_start' in changed and parent_start and start and start < parent_start:
        rows.append(ImpactRow(
            entity_id=entity.pk, entity_name=entity.name, kind=entity.kind,
            direction='upstream', field='scheduled_start',
            current_value=start, impact='warning',
            message=f"Proposed start {start} falls before parent {parent.kind} start {parent_start}.",
        ))
    if 'scheduled_end' in changed and parent_end and end and end > parent_end:
        rows.append(ImpactRow(
            entity_id=entity.pk, entity_name=entity.name, kind=entity.kind,
            direction='upstream', field='scheduled_end',
            current_value=end, impact='warning',
            message=f"Proposed end {end} falls after parent {parent.kind} end {parent_end}.",
        ))
    return rows
