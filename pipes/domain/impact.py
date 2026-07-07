from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Any, Literal, TYPE_CHECKING

if TYPE_CHECKING:
    from pipes.domain.models import Entity


@dataclass
class ImpactRow:
    entity_id:     int
    entity_name:   str
    kind:          str
    direction:     Literal['upstream', 'downstream']
    field:         str | None
    current_value: Any
    impact:        Literal['warning', 'conflict']
    message:       str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ImpactPlan:
    entity:         Any   # Entity — avoid circular import at module level
    change_summary: list[dict] = field(default_factory=list)
    impacts:        list[ImpactRow] = field(default_factory=list)
    can_apply:      bool = True

    def to_dict(self) -> dict:
        return {
            'entity_id':      self.entity.pk,
            'entity_kind':    self.entity.kind,
            'entity_name':    self.entity.name,
            'change_summary': self.change_summary,
            'impacts':        [r.to_dict() for r in self.impacts],
            'can_apply':      self.can_apply,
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
