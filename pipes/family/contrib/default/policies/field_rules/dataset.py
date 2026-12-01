"""Dataset field types (ADR 0038 §2) and exceptions (ADR 0038 §4, dataset rows).

A dataset is In Progress from creation until it is marked Complete and is never Planning (ADR 0037
§2). Named exceptions: `name` (allowed at every stage as `info`; the task-list rename warning is a
graph rule of `DatasetUpdatePolicy`) and `hash_value`, the data-changed signal. The other Key fields
follow their type by stage; `display_name`, `description`, `previous_version`, `location`,
`registration_author`, `relevant_links`, `comments`, `resource_url` and `other` are Non-structural.

The dependents of a dataset are the tasks under it through `used`. Handoff consumers are not
detected: a handoff names models and carries no dataset id, so a hash change can be applied while a
downstream model reads the data.
"""
from pipes.domain.helpers.stage import COMPLETE, IN_PROGRESS, PLANNING, STAGE_LABELS
from pipes.family.contrib.default.policies.field_rules import (
    FieldType, complete_allowed, impact_row, listed,
)

S = FieldType.STRUCTURAL
K = FieldType.KEY
N = FieldType.NON_STRUCTURAL

TYPES = {
    'name': K,
    'display_name': N,
    'description': N,
    'version': K,
    'hash_value': S,
    'previous_version': N,
    'data_format': K,
    'schema_info': K,
    'location': N,
    'registration_author': N,
    'weather_years': K,
    'model_years': K,
    'units': K,
    'temporal_info': K,
    'spatial_info': K,
    'scenarios': K,
    'sensitivities': K,
    'source_code': K,
    'relevant_links': N,
    'comments': N,
    'resource_url': N,
    'other': N,
}

# Longest hash shown in a message.
MAX_HASH_TEXT = 64


def _hash_text(value) -> str:
    """A hash as shown in a message: surrounding whitespace dropped, cut when very long, '(none)' when empty."""
    text = value.strip() if isinstance(value, str) else ('' if value is None else str(value))
    if not text:
        return '(none)'
    return text if len(text) <= MAX_HASH_TEXT else text[:MAX_HASH_TEXT] + '...'


def _same_hash(old, new) -> bool:
    """True when the two hashes are identical after stripping surrounding whitespace.

    A missing hash and an empty one are the same. Case and inner characters are significant.
    """
    def norm(value):
        return value.strip() if isinstance(value, str) else ('' if value is None else value)

    return norm(old) == norm(new)


def _started_tasks(ctx) -> list:
    """Names of the tasks under the dataset that are In Progress or Complete, sorted."""
    stages = ctx.descendant_stages
    return sorted(
        e.name for e in ctx.descendants
        if e.kind == 'task' and stages.get(e.pk) in (IN_PROGRESS, COMPLETE)
    )


def hash_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`hash_value`: the data changed. Shows the old and the new hash.

    Complete dataset: `conflict`. In Progress: `conflict` when a task under the dataset is In
    Progress or Complete, else `warning`. Planning: `info`. A change that is identical after
    stripping surrounding whitespace gives no row.
    """
    old, new = current.get('hash_value'), proposed.get('hash_value')
    if _same_hash(old, new):
        return []
    change = f'Hash {_hash_text(old)} becomes {_hash_text(new)}.'
    prefix = f'hash_value is a Structural field: it says the data changed. {change}'
    label = STAGE_LABELS[stage]
    if stage == COMPLETE:
        return [impact_row(
            entity, field, old, 'conflict',
            f'{prefix} The dataset is {label}, so its data cannot change. To change the data, '
            f'create a new dataset version.',
        )]
    if stage == PLANNING:
        return [impact_row(
            entity, field, old, 'info',
            f'{prefix} The dataset is {label}, so the change is listed for your information.',
        )]
    started = _started_tasks(ctx)
    if started:
        return [impact_row(
            entity, field, old, 'conflict',
            f'{prefix} Tasks under the dataset have started: {listed(started)}. They used the data '
            f'as it was, so the hash cannot change. To change the data, create a new dataset version.',
        )]
    return [impact_row(
        entity, field, old, 'warning',
        f'{prefix} No task under the dataset has started. Review this change with the team before '
        f'applying it.',
    )]


@complete_allowed
def name_rule(entity, stage, field, current, proposed, ctx) -> list:
    """`name` changes at every stage as `info`.

    Tasks that list the old name get their own warnings from `DatasetUpdatePolicy`.
    """
    message = 'name is a Key Non-structural field; the dataset can be renamed at any stage.'
    return [impact_row(entity, field, current.get('name'), 'info', message)]


RULES = {
    'name': name_rule,
    'hash_value': hash_rule,
}
