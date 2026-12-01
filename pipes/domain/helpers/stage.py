"""Entity stage (ADR 0037): Planning, In Progress or Complete.

Planning and In Progress are derived from the graph on every call; only the
Complete mark is stored (`Entity.completed_at`). A task has no stored mark: its
stage follows the `status` of its current version.

Kinds outside the project graph (team, catalog kinds, unknown kinds) have no
stage: `entity_stage` returns None for them and `stages_for` omits them.
"""
from typing import Iterable, Optional

from pipes.domain.impact import ImpactRow
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.domain.utils import downstream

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
        EntityRelationship.objects.filter(label='requires', source_id__in=run_ids)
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
        EntityRelationship.objects.filter(label='runs', source_id__in=project_ids)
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


def in_progress_descendants(entity: Entity) -> list:
    """Descendants of `entity` whose stage is In Progress, ordered by pk."""
    descendants = list(downstream(entity).order_by('pk'))
    stages = stages_for(descendants)
    return [e for e in descendants if stages.get(e.pk) == IN_PROGRESS]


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
