"""Shared validate / plan / apply logic for updating an entity's metadata.

Used by the impact APIs and the project update view so both go through the same
validation, impact analysis and save path.
"""
import copy
import hashlib
import importlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field

from django.db import transaction
from pydantic import BaseModel

from pipes.access.utils import user_has_role_on_object
from pipes.domain.impact import ImpactAnalyzer, ImpactPlan
from pipes.domain.helpers.stage import (
    DERIVE,
    PLANNING,
    entity_stage,
    has_stored_mark,
    reopen,
    set_complete,
    stage_rows,
)
from pipes.domain.helpers.model_rules import sync_model_team_link
from pipes.domain.helpers.team_rules import normalise_team_metadata, team_name_errors
from pipes.domain.models import Entity
from pipes.domain.utils import upstream
from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.policies.field_rules import Context, evaluate
from pipes.family.contrib.default.validators.DatasetValidator import DatasetValidator
from pipes.family.contrib.default.validators.ModelRunValidator import ModelRunValidator
from pipes.family.contrib.default.validators.ModelValidator import ModelValidator
from pipes.family.contrib.default.validators.ProjectRunValidator import ProjectRunValidator
from pipes.family.contrib.default.validators.ProjectValidator import ProjectValidator
from pipes.family.contrib.default.validators.TaskValidator import TaskValidator
from pipes.family.contrib.default.validators.TeamValidator import TeamValidator

__all__ = [
    'VALIDATOR_MAP',
    'EXTRA_VALIDATORS',
    'POST_APPLY_HOOKS',
    'NORMALISERS',
    'normalise_metadata',
    'validate_new_metadata',
    'ApplyResult',
    'metadata_fingerprint',
    'form_fingerprint',
    'owning_project',
    'owning_projects',
    'user_can_update',
    'resolve_validator',
    'schema_class_for',
    'strip_ui_keys',
    'supports_update',
    'validate_metadata',
    'changed_keys',
    'plan_changes',
    'plan_update',
    'apply_update',
]

# Kinds validated by a full per-kind validator (schema plus domain rules), in any family.
VALIDATOR_MAP: dict[str, type[BaseValidator]] = {
    'project': ProjectValidator,
    'project_run': ProjectRunValidator,
    'team': TeamValidator,
    'model': ModelValidator,
    'model_run': ModelRunValidator,
    'dataset': DatasetValidator,
    'task': TaskValidator,
}

# Kind-specific rules beyond the schema, called as ``(owning projects, entity or None, proposed)``.
EXTRA_VALIDATORS: dict[str, Callable[[list[Entity], Entity | None, dict], list[str]]] = {
    'team': team_name_errors,
}

# Kind-specific clean-up applied to submitted metadata before it is validated or stored.
NORMALISERS: dict[str, Callable[[dict], dict]] = {
    'team': normalise_team_metadata,
}


# Kind-specific work run inside ``apply_update``'s transaction once the new version is saved,
# called as ``(entity, old_metadata, new_metadata, user)``. An exception rolls the apply back.
POST_APPLY_HOOKS: dict[str, Callable[[Entity, dict, dict, object], None]] = {
    'model': sync_model_team_link,
}


@dataclass
class ApplyResult:
    ok: bool
    plan: ImpactPlan | None = None
    errors: list[str] = field(default_factory=list)
    # None, 'no_version', 'conflict', 'unconfirmed' or 'invalid'
    reason: str | None = None


def owning_projects(entity) -> list[Entity]:
    """Every project an entity belongs to: itself for a project, else all its project ancestors."""
    if entity.kind == 'project':
        return [entity]
    return list(upstream(entity).filter(kind='project').order_by('pk'))


def owning_project(entity) -> Entity | None:
    """The first project an entity belongs to (see ``owning_projects``), or None."""
    projects = owning_projects(entity)
    return projects[0] if projects else None


def user_can_update(user, entity, min_level: int = 3) -> bool:
    """True for a superuser, or a user holding ``min_level`` on the entity or on any owning project.

    Collaborators are bound to the project, not to each run, so a project's role counts; an
    entity reachable from several projects is editable by a collaborator of any one of them.
    """
    if user.is_superuser:
        return True
    if user_has_role_on_object(user, entity, min_level):
        return True
    return any(
        project.pk != entity.pk and user_has_role_on_object(user, project, min_level)
        for project in owning_projects(entity)
    )


def metadata_fingerprint(metadata: dict) -> str:
    canonical = json.dumps(metadata, sort_keys=True, default=str, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def plan_hash(plan) -> str:
    """A short stable hash of the impact rows of `plan` (severity, entity, field, message).

    The review page carries it so an Apply is tied to the rows the user saw: a plan that
    differs at Apply is shown again instead of being confirmed unseen (ADR 0038 §6).
    """
    # Each row as canonical JSON, so rows sort whatever mix of None and text their fields hold.
    rows = sorted(
        json.dumps([row.impact, row.entity_id, row.field, row.message], sort_keys=True, default=str)
        for row in plan.impacts
    )
    return metadata_fingerprint({'rows': rows})[:16]


def form_fingerprint(entity) -> str:
    """Fingerprint of what the update form shows: the current metadata and the stored mark.

    An entity that is not marked Complete (and every task) has the plain metadata
    fingerprint; a marked one folds the mark in, so a page rendered before another user
    marked or reopened the entity no longer matches.
    """
    version = entity.current_version
    metadata = version.metadata if version else {}
    if has_stored_mark(entity) and entity.completed_at is not None:
        return metadata_fingerprint({'metadata': metadata, 'completed': True})
    return metadata_fingerprint(metadata)


def resolve_validator(entity) -> type[BaseValidator] | None:
    return VALIDATOR_MAP.get(entity.kind)


def supports_update(entity) -> bool:
    """True when the entity's kind has a full per-kind validator and so can be edited."""
    return resolve_validator(entity) is not None


def strip_ui_keys(metadata: dict) -> dict:
    """A copy of ``metadata`` without top-level keys that start with ``_``.

    Those keys are UI-only (e.g. ``_entity_pk``, ``_kind_label`` posted by the pipeline
    panel) and are never validated, compared, planned or stored. Nested keys are untouched.
    """
    if not isinstance(metadata, dict):
        return {}
    return {k: v for k, v in metadata.items() if not (isinstance(k, str) and k.startswith('_'))}


def _legacy_schema_class(entity) -> type[BaseModel] | None:
    """Find the family's `<Kind>Schema` class, e.g. ModelSchema; None if the family has no module."""
    try:
        module = importlib.import_module(
            f'pipes.family.contrib.{entity.family}.schemas.{entity.kind}'
        )
    except ImportError:
        return None
    wanted = f'{entity.kind.replace("_", "")}schema'
    for attr in dir(module):
        if attr.lower() == wanted:
            return getattr(module, attr)
    return None


def schema_class_for(entity) -> type[BaseModel] | None:
    validator_cls = resolve_validator(entity)
    if validator_cls is not None:
        return validator_cls.SCHEMA_CLASS
    return _legacy_schema_class(entity)


def _name_length_errors(proposed: dict) -> list[str]:
    """The entity name is mirrored into Entity.name, which has a fixed column width."""
    limit = Entity._meta.get_field('name').max_length
    name = proposed.get('name')
    if isinstance(name, str) and len(name) > limit:
        return [f"Field 'name': must be at most {limit} characters."]
    return []


def _blank_name_errors(kind: str, proposed: dict, existing: list[str]) -> list[str]:
    """A blank ``name`` would leave ``Entity.name`` disagreeing with the metadata, whatever the schema allows.

    A team has its own name rule, and a schema that already reports the name needs no second message.
    """
    name = proposed.get('name')
    if kind == 'team' or not isinstance(name, str) or name.strip():
        return []
    if any(error.startswith("Field 'name'") for error in existing):
        return []
    return ["Field 'name': must not be blank."]


def normalise_metadata(kind: str, metadata: dict) -> dict:
    """Apply the kind's normaliser to ``metadata``; identity for a kind without one."""
    normaliser = NORMALISERS.get(kind)
    return normaliser(metadata) if normaliser else metadata


def validate_metadata(entity, proposed: dict) -> list[str]:
    errors = _schema_errors(entity, proposed) + _name_length_errors(proposed)
    errors += _blank_name_errors(entity.kind, proposed, errors)
    extra = EXTRA_VALIDATORS.get(entity.kind)
    if extra is not None:
        errors += extra(owning_projects(entity), entity, proposed)
    return errors


def validate_new_metadata(kind: str, parent: Entity, proposed: dict) -> tuple[dict, list[str]]:
    """Normalise and validate metadata for a new ``kind`` entity under ``parent``.

    Returns ``(normalised, errors)``. Raises ``ValueError`` for a kind without a validator.
    """
    validator_cls = VALIDATOR_MAP.get(kind)
    if validator_cls is None:
        raise ValueError(f'Cannot create an entity of kind {kind!r}.')
    normalised = normalise_metadata(kind, strip_ui_keys(proposed))
    validator = validator_cls(normalised)
    validator.validate()
    errors = list(validator.errors) + _name_length_errors(normalised)
    errors += _blank_name_errors(kind, normalised, errors)
    extra = EXTRA_VALIDATORS.get(kind)
    if extra is not None:
        errors += extra([parent], None, normalised)
    return normalised, errors


def _schema_errors(entity, proposed: dict) -> list[str]:
    validator_cls = resolve_validator(entity)
    if validator_cls is not None:
        validator = validator_cls(proposed)
        validator.validate()
        return list(validator.errors)

    schema_cls = _legacy_schema_class(entity)
    if schema_cls is None:
        return []
    try:
        schema_cls(**proposed)
    except Exception as e:
        return [str(e)]
    return []


def changed_keys(entity, proposed: dict) -> dict:
    version = entity.current_version
    current = version.metadata if version else {}
    return {k: v for k, v in proposed.items() if current.get(k) != v}


def plan_changes(
    entity, changes: dict, proposed: dict | None = None, stage=DERIVE, ctx: Context | None = None,
) -> ImpactPlan:
    """Impact plan for `changes`: the policies' rows plus the field-rules rows of the entity's own changes.

    `changes` is a patch: a key whose value equals the stored one is not a change. The
    field rules (ADR 0038 §3) read `proposed`, the whole metadata the entity would have
    (default: the stored metadata with `changes` laid over it), so a stored key a full
    proposal omits counts as changed. The stage is the one the entity has before this
    change, read from `entity` as passed (callers hand in a freshly loaded entity) unless
    the caller supplies `stage`; a kind without a stage gets no field-rules rows and is
    handed to its policy as Planning. A `conflict` row makes the plan unappliable.
    """
    changes = normalise_metadata(entity.kind, strip_ui_keys(changes))
    if stage is DERIVE:
        stage = entity_stage(entity)
    plan = ImpactAnalyzer(entity, changes, stage=stage or PLANNING).analyze()
    version = entity.current_version
    current = strip_ui_keys(version.metadata) if version else {}
    if proposed is None:
        proposed = {**current, **changes}
    rule_rows = evaluate(entity, stage, current, proposed, ctx or Context(entity=entity))
    plan.impacts.extend(rule_rows)
    if any(row.impact == 'conflict' for row in rule_rows):
        plan.can_apply = False
    return plan


def plan_update(
    entity, proposed: dict, complete: bool | None = None, stage=DERIVE, ctx: Context | None = None,
) -> ImpactPlan:
    """Impact plan for `proposed`; `complete` (True mark, False reopen, None leave) adds the stage change.

    A stage change adds a Stage row to the change summary and, when marking Complete, a
    warning row per descendant still In Progress. The field rules read the stage the
    entity has before this change, derived once here (or given as `stage`), and the
    whole proposal, so a stored key the proposal omits counts as changed.
    """
    proposed = normalise_metadata(entity.kind, strip_ui_keys(proposed))
    if stage is DERIVE:
        stage = entity_stage(entity)
    plan = plan_changes(
        entity, changed_keys(entity, proposed), proposed=proposed, stage=stage, ctx=ctx,
    )
    change_rows, warning_rows = stage_rows(entity, complete, before=stage)
    plan.change_summary = change_rows + plan.change_summary
    plan.impacts.extend(warning_rows)
    return plan


def apply_update(
    entity, proposed: dict, user=None, *, complete: bool | None = None,
    confirm_warnings: bool = False,
) -> ApplyResult:
    """Validate and save `proposed` as the current version's metadata.

    `user`, when authenticated, is recorded as the version's `updated_by`; the
    version's `updated_at` is refreshed on every successful write. `complete` marks
    (True) or reopens (False) the entity in the same transaction once the metadata is
    saved, and None leaves the mark alone; the field rules are checked against the
    stage the entity has before this call. ValueError for a kind with no stored mark.

    A plan with a warning row is applied only when `confirm_warnings` is True; otherwise
    nothing is written and the result has `reason='unconfirmed'` (ADR 0038 §6). A plan with
    only info rows, and a stage-only change, need no confirmation.
    """
    if complete is not None and not has_stored_mark(entity):
        raise ValueError(f'A {entity.kind} has no stored Complete mark.')
    version = entity.current_version
    if version is None:
        return ApplyResult(ok=False, plan=None, errors=[], reason='no_version')

    proposed = normalise_metadata(entity.kind, strip_ui_keys(proposed))
    plan = plan_update(entity, proposed, complete=complete)
    if not plan.can_apply:
        return ApplyResult(ok=False, plan=plan, errors=[], reason='conflict')

    errors = validate_metadata(entity, proposed)
    if errors:
        return ApplyResult(ok=False, plan=plan, errors=errors, reason='invalid')

    if plan.needs_confirm and not confirm_warnings:
        return ApplyResult(ok=False, plan=plan, errors=[], reason='unconfirmed')

    old_metadata = normalise_metadata(entity.kind, strip_ui_keys(copy.deepcopy(version.metadata)))
    with transaction.atomic():
        version.metadata = proposed
        update_fields = ['metadata', 'updated_at']
        if user is not None and getattr(user, 'is_authenticated', False):
            version.updated_by = user
            update_fields.append('updated_by')
        version.save(update_fields=update_fields)
        new_name = proposed.get('name')
        if new_name and new_name != entity.name:
            entity.name = new_name
            entity.save(update_fields=['name'])
        hook = POST_APPLY_HOOKS.get(entity.kind)
        if hook is not None:
            hook(entity, old_metadata, proposed, user)
        if complete is True:
            set_complete(entity, user)
        elif complete is False:
            reopen(entity)

    return ApplyResult(ok=True, plan=plan, errors=[], reason=None)
