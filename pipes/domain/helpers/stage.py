"""Entity stage (ADR 0037): Planning, In Progress or Complete.

Planning and In Progress are derived from the graph on every call; only the
Complete mark is stored (`Entity.completed_at`). A task has no stored mark: its
stage follows the `status` of its current version.

Kinds outside the project graph (team, catalog kinds, unknown kinds) have no
stage: `entity_stage` returns None for them and `stages_for` omits them.
"""
import copy
from typing import Iterable, Optional

from django.utils import timezone

from pipes.domain.impact import ImpactRow
from pipes.domain.models import Entity, EntityRelationship, EntityVersion

PLANNING = 'planning'
IN_PROGRESS = 'in_progress'
COMPLETE = 'complete'

STAGE_LABELS = {
    PLANNING: 'Planning',
    IN_PROGRESS: 'In Progress',
    COMPLETE: 'Complete',
}

# Task status -> stage; a missing or unknown status is Planning.
TASK_STATUS_STAGE = {
    'PENDING': PLANNING,
    'RUNNING': IN_PROGRESS,
    'FAILURE': IN_PROGRESS,
    'SUCCESS': COMPLETE,
}

# Fields that may still change while an entity is Complete: free text that does not
# affect the graph, where the kind's schema has it, plus `status` for a task (the
# reopen path, since a task is Complete exactly when its status is SUCCESS).
COMPLETE_EDITABLE = {
    'project': frozenset({'description'}),
    'project_run': frozenset({'description'}),
    'model': frozenset({'description', 'display_name'}),
    'model_run': frozenset({'description', 'notes'}),
    'dataset': frozenset({'description', 'display_name'}),
    'task': frozenset({'description', 'notes', 'status'}),
}

STAGE_KINDS = frozenset({'project', 'project_run', 'model', 'model_run', 'dataset', 'task'})

# Kinds whose Complete is a stored mark; a task is Complete exactly when its status is SUCCESS.
MARK_KINDS = STAGE_KINDS - {'task'}

# Edges from a parent to its children in the project hierarchy (ADR 0007). `handoff`,
# `affiliated` and `_contains` link peers or teams, not children.
HIERARCHY_LABELS = ('runs', 'requires', 'performs', 'produced', 'used')


def _performing_models(model_ids) -> set:
    """Ids among `model_ids` that have a model run (a `performs` edge)."""
    if not model_ids:
        return set()
    return set(
        EntityRelationship.objects.filter(label='performs', source_id__in=model_ids)
        .values_list('source_id', flat=True)
    )


def _runs_with_progress(run_ids) -> set:
    """Ids among `run_ids` with a model that is In Progress or Complete."""
    if not run_ids:
        return set()
    edges = list(
        EntityRelationship.objects.filter(
            label='requires', source_id__in=run_ids, target__kind='model',
        )
        .values_list('source_id', 'target_id', 'target__completed_at')
    )
    performing = _performing_models({target for _, target, _ in edges})
    return {
        run_id for run_id, model_id, completed_at in edges
        if completed_at is not None or model_id in performing
    }


def _projects_with_progress(project_ids) -> set:
    """Ids among `project_ids` with a project run that is In Progress or Complete."""
    if not project_ids:
        return set()
    edges = list(
        EntityRelationship.objects.filter(
            label='runs', source_id__in=project_ids, target__kind='project_run',
        )
        .values_list('source_id', 'target_id', 'target__completed_at')
    )
    progressed = _runs_with_progress({target for _, target, _ in edges})
    return {
        project_id for project_id, run_id, completed_at in edges
        if completed_at is not None or run_id in progressed
    }


def _task_stages(task_ids) -> dict:
    stages = {pk: PLANNING for pk in task_ids}
    if not task_ids:
        return stages
    rows = EntityVersion.objects.filter(
        entity_id__in=task_ids, is_current=True,
    ).values_list('entity_id', 'metadata')
    for entity_id, metadata in rows:
        status = metadata.get('status') if isinstance(metadata, dict) else None
        if isinstance(status, str):
            stages[entity_id] = TASK_STATUS_STAGE.get(status.strip().upper(), PLANNING)
    return stages


def stages_for(entities: Iterable[Entity]) -> dict:
    """Stage of every entity that has one, keyed by pk.

    The query count depends on the kinds present, not on how many entities there
    are: at most one query per level of the graph below each kind.
    """
    result = {}
    by_kind = {}
    for entity in entities:
        if entity.kind in STAGE_KINDS:
            by_kind.setdefault(entity.kind, []).append(entity)

    def partition(kind, derive):
        """Marked entities are Complete; `derive(unmarked_ids)` gives those In Progress."""
        group = by_kind.get(kind, [])
        unmarked = [e.pk for e in group if e.completed_at is None]
        active = derive(unmarked) if unmarked else set()
        for e in group:
            if e.completed_at is not None:
                result[e.pk] = COMPLETE
            else:
                result[e.pk] = IN_PROGRESS if e.pk in active else PLANNING

    partition('project', _projects_with_progress)
    partition('project_run', _runs_with_progress)
    partition('model', _performing_models)
    # A model run and a dataset record something that happened: never Planning.
    partition('model_run', lambda ids: set(ids))
    partition('dataset', lambda ids: set(ids))

    task_ids = [e.pk for e in by_kind.get('task', [])]
    result.update(_task_stages(task_ids))
    return result


def entity_stage(entity: Entity) -> Optional[str]:
    """Stage of one entity, or None for a kind that has no stage."""
    return stages_for([entity]).get(entity.pk)


def stage_context(entity: Entity) -> dict:
    """Template context for one entity's stage badge: `stage` and `stage_label` (both None when it has none)."""
    stage = entity_stage(entity)
    return {'stage': stage, 'stage_label': STAGE_LABELS.get(stage)}


def stage_contexts(entities: Iterable[Entity]) -> dict:
    """`stage_context` for many entities at once, keyed by pk, from one `stages_for` call (list pages)."""
    entities = list(entities)
    stages = stages_for(entities)
    return {
        e.pk: {'stage': stages.get(e.pk), 'stage_label': STAGE_LABELS.get(stages.get(e.pk))}
        for e in entities
    }


def hierarchy_descendants(entity: Entity) -> list:
    """Entities below `entity` through the hierarchy edges only, ordered by pk.

    A model's `handoff` peers, its affiliated team and a project's teams are not
    descendants. One query per level of the graph.
    """
    seen = {entity.pk}
    frontier = {entity.pk}
    while frontier:
        targets = set(
            EntityRelationship.objects.filter(
                label__in=HIERARCHY_LABELS, source_id__in=frontier,
            ).values_list('target_id', flat=True)
        )
        frontier = targets - seen
        seen |= frontier
    seen.discard(entity.pk)
    return list(Entity.objects.filter(pk__in=seen).order_by('pk')) if seen else []


def in_progress_descendants(entity: Entity) -> list:
    """Hierarchy descendants of `entity` whose stage is In Progress, ordered by pk."""
    descendants = hierarchy_descendants(entity)
    stages = stages_for(descendants)
    return [e for e in descendants if stages.get(e.pk) == IN_PROGRESS]


def has_stored_mark(entity: Entity) -> bool:
    """True when the entity's Complete is a stored mark a person sets (not a task)."""
    return entity.kind in MARK_KINDS


def _require_mark_kind(entity: Entity) -> None:
    if not has_stored_mark(entity):
        raise ValueError(f'A {entity.kind} has no stored Complete mark.')


def set_complete(entity: Entity, user=None) -> None:
    """Mark `entity` Complete. Marking an entity that is already marked keeps the first mark."""
    _require_mark_kind(entity)
    if entity.completed_at is not None:
        return
    entity.completed_at = timezone.now()
    entity.completed_by = user if getattr(user, 'is_authenticated', False) else None
    entity.save(update_fields=['completed_at', 'completed_by'])


def reopen(entity: Entity) -> None:
    """Clear the Complete mark; a no-op on an entity that is not marked."""
    _require_mark_kind(entity)
    if entity.completed_at is None and entity.completed_by_id is None:
        return
    entity.completed_at = None
    entity.completed_by = None
    entity.save(update_fields=['completed_at', 'completed_by'])


# Field name of the Changes-table row that shows a stage change.
STAGE_ROW_FIELD = 'Stage'

# Default of a `stage`/`before` argument: derive the stage from the entity.
DERIVE = object()


def _stage_change(entity: Entity, complete: Optional[bool], before=DERIVE) -> Optional[tuple]:
    """(from stage, to stage) when `complete` changes the entity's mark, else None.

    `complete` is the wanted state: True marks, False reopens, None leaves it alone.
    `before` is the entity's stage before the change when the caller already has it;
    it is derived when not given.
    """
    if complete is None or not has_stored_mark(entity):
        return None
    marked = entity.completed_at is not None
    if complete == marked:
        return None
    if before is DERIVE:
        before = entity_stage(entity)
    if complete:
        return before, COMPLETE
    unmarked = copy.copy(entity)
    unmarked.completed_at = None
    return before, entity_stage(unmarked)


def _change_rows(change: Optional[tuple]) -> list:
    if change is None:
        return []
    before, after = change
    return [{'field': STAGE_ROW_FIELD, 'from': STAGE_LABELS[before], 'to': STAGE_LABELS[after]}]


def _warning_rows(entity: Entity, change: Optional[tuple]) -> list:
    if change is None or change[1] != COMPLETE:
        return []
    from pipes.family.utils import get_kind_label

    label = get_kind_label(entity.family, entity.kind)
    return [
        ImpactRow(
            entity_id=child.pk,
            entity_name=child.name,
            kind=child.kind,
            direction='downstream',
            field=None,
            current_value=None,
            impact='warning',
            message=(
                f'{child.name} is still In Progress. Marking the {label} Complete does not '
                f'change it.'
            ),
        )
        for child in in_progress_descendants(entity)
    ]


def stage_rows(entity: Entity, complete: Optional[bool], before=DERIVE) -> tuple:
    """`(change rows, warning rows)` for `complete`, deriving the stage change once."""
    change = _stage_change(entity, complete, before)
    return _change_rows(change), _warning_rows(entity, change)


def stage_change_rows(entity: Entity, complete: Optional[bool]) -> list:
    """The Changes-table row for a stage change, or [] when `complete` changes nothing."""
    return _change_rows(_stage_change(entity, complete))


def stage_warning_rows(entity: Entity, complete: Optional[bool]) -> list:
    """One `warning` row per descendant still In Progress when `entity` is being marked Complete."""
    return _warning_rows(entity, _stage_change(entity, complete))


def complete_lock_rows(entity: Entity, changes: dict, stage: Optional[str] = None) -> list:
    """One `conflict` row per changed field that a Complete entity does not allow.

    `changes` holds only the metadata keys that differ from the current version, so a
    submit that changes nothing in the metadata (a stage-only change) gives no rows.
    `stage` is the entity's stage before the submit; it is derived when not given. An
    entity that is not Complete, or whose kind has no stage, is never locked.
    """
    if not changes:
        return []
    if stage is None:
        stage = entity_stage(entity)
    if stage != COMPLETE:
        return []
    from pipes.family.utils import get_kind_label

    allowed = COMPLETE_EDITABLE.get(entity.kind, frozenset())
    label = get_kind_label(entity.family, entity.kind)
    return [
        ImpactRow(
            entity_id=entity.pk,
            entity_name=entity.name,
            kind=entity.kind,
            direction='upstream',
            field=name,
            current_value=None,
            impact='conflict',
            message=f'{name} cannot change while the {label} is Complete. Reopen it first.',
        )
        for name in changes
        if name not in allowed
    ]
