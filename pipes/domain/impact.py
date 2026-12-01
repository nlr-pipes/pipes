from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Any, Literal, TYPE_CHECKING

if TYPE_CHECKING:
    from pipes.domain.models import Entity


# The impact severities, in increasing order of weight (ADR 0038 §6):
# info is shown only, warning needs the confirm tick, conflict blocks the apply.
IMPACT_LEVELS = ('info', 'warning', 'conflict')


def check_impact_level(level) -> str:
    """Return `level` when it is a known severity; ValueError otherwise."""
    if level not in IMPACT_LEVELS:
        raise ValueError(f'Unknown impact severity {level!r}; expected one of {IMPACT_LEVELS}.')
    return level


@dataclass
class ImpactRow:
    entity_id:     int
    entity_name:   str
    kind:          str
    direction:     Literal['upstream', 'downstream']
    field:         str | None
    current_value: Any
    impact:        Literal['info', 'warning', 'conflict']
    message:       str

    def __post_init__(self):
        check_impact_level(self.impact)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ImpactPlan:
    entity:         Any   # Entity — avoid circular import at module level
    change_summary: list[dict] = field(default_factory=list)
    impacts:        list[ImpactRow] = field(default_factory=list)
    can_apply:      bool = True

    @property
    def needs_confirm(self) -> bool:
        """True when any row is a warning: the plan applies only after the user confirms it."""
        return any(row.impact == 'warning' for row in self.impacts)

    def to_dict(self) -> dict:
        return {
            'entity_id':      self.entity.pk,
            'entity_kind':    self.entity.kind,
            'entity_name':    self.entity.name,
            'change_summary': self.change_summary,
            'impacts':        [r.to_dict() for r in self.impacts],
            'can_apply':      self.can_apply,
            'needs_confirm':  self.needs_confirm,
        }


class FieldUpdatePolicy:
    """Base protocol / no-op implementation. Subclass and override as needed."""

    def check_as_upstream(
        self,
        entity: Any,
        proposed: dict,
        child: Any,
        child_metadata: dict,
    ) -> list[ImpactRow]:
        """Called when `entity` is being changed and `child` is downstream."""
        return []

    def check_as_downstream(
        self,
        entity: Any,
        entity_metadata: dict,
        parent: Any,
        proposed: dict,
    ) -> list[ImpactRow]:
        """Called when `parent` is being changed and `entity` is upstream."""
        return []


class ImpactAnalyzer:
    def __init__(self, entity, proposed_changes: dict, stage: str | None = None):
        self.entity = entity
        self.stage = stage
        self.proposed = proposed_changes
        current = entity.current_version
        self.merged = {**(current.metadata if current else {}), **proposed_changes}

    def analyze(self) -> ImpactPlan:
        # Import inside method to avoid circular imports
        from pipes.domain.utils import downstream, upstream
        from pipes.family.utils import get_update_policy_class

        from pipes.domain.helpers.stage import PLANNING, entity_stage

        rows = []
        policy_cls = get_update_policy_class(self.entity.family)
        if policy_cls is None:
            return ImpactPlan(entity=self.entity, change_summary=self._build_change_summary(), impacts=[], can_apply=True)
        orchestrator = policy_cls()
        # A kind without a stage is handed to its policy as Planning.
        stage = self.stage or entity_stage(self.entity) or PLANNING
        changed_policy = orchestrator.get_policy_for_kind(self.entity.kind)
        changed_policy.stage = stage

        # The two loops run only for a policy that overrides the check (the base ones do nothing),
        # and the metadata they need is loaded for all entities at once, never per entity.
        if self._overrides(changed_policy, 'check_as_upstream'):
            children = list(
                downstream(self.entity).prefetch_related(self._current_version_prefetch())
            )
            for child in children:
                child_meta = child.current_versions[0].metadata if child.current_versions else {}
                rows.extend(
                    changed_policy.check_as_upstream(self.entity, self.merged, child, child_meta)
                )

        if self._overrides(changed_policy, 'check_as_downstream'):
            current = self.entity.current_version
            entity_meta = current.metadata if current else {}
            for parent in upstream(self.entity).select_related():
                rows.extend(
                    changed_policy.check_as_downstream(self.entity, entity_meta, parent, self.merged)
                )

        for row in rows:
            check_impact_level(row.impact)
        can_apply = not any(r.impact == 'conflict' for r in rows)
        return ImpactPlan(
            entity=self.entity,
            change_summary=self._build_change_summary(),
            impacts=rows,
            can_apply=can_apply,
        )

    @staticmethod
    def _overrides(policy, method: str) -> bool:
        """True when `policy` defines `method` itself (the base policies' versions return nothing)."""
        from pipes.family.common.policies import BaseUpdatePolicy
        cls = type(policy)
        return getattr(cls, method) not in (
            getattr(FieldUpdatePolicy, method), getattr(BaseUpdatePolicy, method),
        )

    @staticmethod
    def _current_version_prefetch():
        from django.db.models import Prefetch
        from pipes.domain.models import EntityVersion
        return Prefetch(
            'versions', queryset=EntityVersion.objects.filter(is_current=True),
            to_attr='current_versions',
        )

    def _build_change_summary(self) -> list[dict]:
        current_version = self.entity.current_version
        if not current_version:
            return [{'field': k, 'from': None, 'to': v} for k, v in self.proposed.items()]
        current = current_version.metadata
        return [
            {'field': k, 'from': current.get(k), 'to': v}
            for k, v in self.proposed.items()
            if current.get(k) != v
        ]
