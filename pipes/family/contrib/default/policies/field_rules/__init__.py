"""Field rules (ADR 0038): the type of every schema field and what an edit of it means.

Each kind has a module (`project.py`, `project_run.py`, `model.py`, `model_run.py`, `dataset.py`,
`task.py`) with `TYPES` (field name -> `FieldType`, every top-level field of the kind's schema) and
`RULES` (field name -> a named exception that replaces the generic row for that field). This file holds
the engine: `evaluate` turns one proposed change into `ImpactRow`s from the field type, the entity's
stage and the kind's exceptions.

A rule is called as `rule(entity, stage, field, current, proposed, ctx)` and returns a list of
`ImpactRow`; `current` and `proposed` are the whole metadata dicts without their `_` keys.
"""
import json
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from functools import cached_property
from importlib import import_module
from typing import Any, Callable, Optional

from pipes.domain.helpers.stage import (
    COMPLETE, IN_PROGRESS, PLANNING, STAGE_LABELS, hierarchy_ancestors, hierarchy_descendants, stages_for,
)
from pipes.domain.impact import ImpactRow
from pipes.domain.models import Entity, EntityRelationship, EntityVersion
from pipes.family.common.date_range import (
    DATE_FIELDS, DATE_RULE_KINDS, DATED_ANCESTOR_KINDS, DATED_DESCENDANT_KINDS, date_impacts,
)

__all__ = [
    'FieldType',
    'Context',
    'field_type',
    'changed_fields',
    'type_rows',
    'impact_row',
    'listed',
    'BY_STAGE',
    'MAX_LISTED',
    'complete_allowed',
    'complete_partly_allowed',
    'complete_editable',
    'complete_editable_labels',
    'evaluate',
    'RULE_KINDS',
]

# The kinds that have field rules, i.e. the kinds of the project graph.
RULE_KINDS = ('project', 'project_run', 'model', 'model_run', 'dataset', 'task')

# Longest text shown as a row's current value.
MAX_VALUE_TEXT = 80

# Severity of a change that is graded only by the stage.
BY_STAGE = {PLANNING: 'info', IN_PROGRESS: 'warning', COMPLETE: 'conflict'}

# Most names listed in one message.
MAX_LISTED = 10


class FieldType(str, Enum):
    """How much an edit of a field matters (ADR 0038 §2)."""

    STRUCTURAL = 'structural'
    KEY = 'key'
    NON_STRUCTURAL = 'non_structural'

    @property
    def label(self) -> str:
        return TYPE_LABELS[self]


TYPE_LABELS = {
    FieldType.STRUCTURAL: 'Structural',
    FieldType.KEY: 'Key Non-structural',
    FieldType.NON_STRUCTURAL: 'Non-structural',
}


@dataclass
class Context:
    """What a rule may need besides the two metadata dicts.

    `today` is the clock (a parameter, so a rule is testable); `descendants` and
    `descendant_stages` load the hierarchy below `entity` and its stages on first use, once.
    `dataset_metadata` holds the stored metadata of the datasets below the entity;
    `run_dataset_names` the dataset names produced by each model run above it.
    The date rule reads `dated_descendants` / `descendant_metadata` (the descendants that carry
    dates and their stored metadata) and `dated_ancestors` / `ancestor_metadata` (the same above).
    """

    entity: Optional[Entity] = None
    today: date = field(default_factory=date.today)

    @cached_property
    def descendants(self) -> list:
        return hierarchy_descendants(self.entity) if self.entity is not None else []

    @cached_property
    def descendant_stages(self) -> dict:
        return stages_for(self.descendants)

    @cached_property
    def dated_descendants(self) -> list:
        return [e for e in self.descendants if e.kind in DATED_DESCENDANT_KINDS]

    @cached_property
    def descendant_metadata(self) -> dict:
        return _current_metadata(self.dated_descendants)

    @cached_property
    def dataset_metadata(self) -> dict:
        """Stored metadata of the datasets below the entity, keyed by pk (one query, on first use)."""
        return _current_metadata([e for e in self.descendants if e.kind == 'dataset'])

    @cached_property
    def dated_ancestors(self) -> list:
        if self.entity is None:
            return []
        return [e for e in hierarchy_ancestors(self.entity) if e.kind in DATED_ANCESTOR_KINDS]

    @cached_property
    def ancestor_metadata(self) -> dict:
        return _current_metadata(self.dated_ancestors)

    @cached_property
    def run_dataset_names(self) -> list:
        """One set per model run above the entity: the names of the datasets the run produces (one query)."""
        if self.entity is None:
            return []
        runs = {e.pk: set() for e in hierarchy_ancestors(self.entity) if e.kind == 'model_run'}
        if runs:
            for source_id, name in EntityRelationship.objects.filter(
                label='produced', source_id__in=runs,
            ).values_list('source_id', 'target__name'):
                runs[source_id].add(name)
        return list(runs.values())

    def kind_label(self, entity: Entity) -> str:
        """Display label of `entity`'s kind, looked up once per kind for this context."""
        cache = self.__dict__.setdefault('_kind_labels', {})
        key = (entity.family, entity.kind)
        if key not in cache:
            from pipes.family.utils import get_kind_label

            cache[key] = get_kind_label(entity.family, entity.kind)
        return cache[key]


def _current_metadata(entities: list) -> dict:
    """Stored metadata of each entity's current version, keyed by pk, in one query."""
    if not entities:
        return {}
    return dict(
        EntityVersion.objects.filter(
            entity_id__in=[e.pk for e in entities], is_current=True,
        ).values_list('entity_id', 'metadata')
    )


def _kind_module(kind: str):
    """The field-rules module of `kind`, or None for a kind without rules."""
    if kind not in RULE_KINDS:
        return None
    return import_module(f'{__name__}.{kind}')


def field_type(kind: str, name: str) -> FieldType:
    """The type of field `name` of `kind`; Structural when the field is not listed."""
    module = _kind_module(kind)
    if module is None:
        return FieldType.STRUCTURAL
    return module.TYPES.get(name, FieldType.STRUCTURAL)


def _own_keys(metadata) -> dict:
    """`metadata` without its top-level `_` keys (UI-only, never a change)."""
    if not isinstance(metadata, dict):
        return {}
    return {k: v for k, v in metadata.items() if not (isinstance(k, str) and k.startswith('_'))}


def changed_fields(current: dict, proposed: dict) -> set:
    """Names whose value differs between `current` and `proposed`.

    The union of both key sets is compared, so a stored key a full proposal omits counts as
    changed (it is dropped when the proposal is stored). `_` keys are never a change.
    """
    current, proposed = _own_keys(current), _own_keys(proposed)
    return {k for k in current.keys() | proposed.keys() if current.get(k) != proposed.get(k)}


def complete_allowed(rule: Callable) -> Callable:
    """Mark a named exception that lets its field change while the entity is Complete."""
    rule.allowed_when_complete = True
    return rule


def complete_partly_allowed(note: str) -> Callable:
    """Mark a named exception that lets part of its field change while the entity is Complete.

    `note` says which part, for the Stage help text ("only the name and description of a
    milestone"). The field is not in `complete_editable`; `complete_editable_labels` lists it
    with the note.
    """
    def mark(rule: Callable) -> Callable:
        rule.complete_note = note
        return rule

    return mark


def complete_editable(kind: str) -> list:
    """Sorted names of the fields that can change while a `kind` entity is Complete.

    The Non-structural fields and the fields whose exception is marked `complete_allowed`.
    """
    module = _kind_module(kind)
    if module is None:
        return []
    names = {name for name, ftype in module.TYPES.items() if ftype is FieldType.NON_STRUCTURAL}
    names |= {name for name, rule in module.RULES.items() if getattr(rule, 'allowed_when_complete', False)}
    return sorted(names)


def complete_editable_labels(kind: str) -> list:
    """Sorted display labels for the Stage help text: `complete_editable` names, plus each partly
    allowed field with its qualifier ("milestones (only the name and description of a milestone)")."""
    module = _kind_module(kind)
    if module is None:
        return []
    labels = [name.replace('_', ' ') for name in complete_editable(kind)]
    labels += [
        f'{name.replace("_", " ")} ({rule.complete_note})'
        for name, rule in module.RULES.items() if getattr(rule, 'complete_note', None)
    ]
    return sorted(labels)


def display_value(value: Any) -> Any:
    """A value for a row's `current_value` cell: scalars as they are, lists and dicts as short JSON."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    try:
        text = json.dumps(value, default=str)
    except (TypeError, ValueError):
        text = str(value)
    return text if len(text) <= MAX_VALUE_TEXT else text[:MAX_VALUE_TEXT] + '...'


def impact_row(entity: Entity, field: str, current_value: Any, impact: str, message: str) -> ImpactRow:
    """An `ImpactRow` on `entity` itself for one field of its own change."""
    return ImpactRow(
        entity_id=entity.pk, entity_name=entity.name, kind=entity.kind, direction='upstream',
        field=field, current_value=display_value(current_value), impact=impact, message=message,
    )


def listed(items: list) -> str:
    """`items` joined for a message, cut after MAX_LISTED."""
    shown = ', '.join(items[:MAX_LISTED])
    return shown + (f' and {len(items) - MAX_LISTED} more' if len(items) > MAX_LISTED else '')


def type_rows(entity: Entity, stage: str, name: str, current: dict, ctx: Context) -> list:
    """The generic row for one changed field: by its type and the entity's stage (ADR 0038 §3).

    Non-structural gives no row; Key Non-structural and Structural give `info` in Planning,
    `warning` in In Progress and `conflict` in Complete.
    """
    ftype = field_type(entity.kind, name)
    if ftype is FieldType.NON_STRUCTURAL:
        return []
    label = ctx.kind_label(entity)
    stage_label = STAGE_LABELS[stage]
    prefix = f'{name} is a {ftype.label} field.'
    if stage == COMPLETE:
        impact = 'conflict'
        message = f'{prefix} It cannot change while the {label} is Complete. Reopen it first.'
    elif stage == IN_PROGRESS:
        impact = 'warning'
        message = (
            f'{prefix} The {label} is {stage_label}, so review this change with the team '
            f'before applying it.'
        )
    else:
        impact = 'info'
        message = f'{prefix} The {label} is {stage_label}, so the change is listed for your information.'
    return [
        ImpactRow(
            entity_id=entity.pk,
            entity_name=entity.name,
            kind=entity.kind,
            direction='upstream',
            field=name,
            current_value=display_value(current.get(name)),
            impact=impact,
            message=message,
        )
    ]


def evaluate(entity: Entity, stage: Optional[str], current: dict, proposed: dict, ctx: Context) -> list:
    """`ImpactRow`s for the changes from `current` to `proposed` metadata of `entity` (ADR 0038 §3).

    For each changed field a kind exception wins, else the field's type decides; the date fields
    of a project, project run, model and task go to the shared date rule (ADR 0038 §5). An entity with
    no stage, or of a kind without field rules (team, catalog kinds), gets no rows.
    """
    module = _kind_module(entity.kind)
    if stage is None or module is None:
        return []
    current, proposed = _own_keys(current), _own_keys(proposed)
    rows = []
    dates_done = False
    for name in sorted(changed_fields(current, proposed)):
        if name in DATE_FIELDS and entity.kind in DATE_RULE_KINDS:
            # One shared rule decides both date fields (replacing the generic Structural row).
            if not dates_done:
                rows.extend(date_impacts(entity, stage, current, proposed, ctx))
                dates_done = True
            continue
        rule = module.RULES.get(name)
        if rule is not None:
            rows.extend(rule(entity, stage, name, current, proposed, ctx))
        else:
            rows.extend(type_rows(entity, stage, name, current, ctx))
    return rows
