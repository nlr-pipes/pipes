"""Create a new entity, its first version and its link to a parent in one transaction."""
from django.db import transaction

from pipes.domain.models import Entity, EntityRelationship, EntityVersion

__all__ = ['create_entity_from_metadata']


def create_entity_from_metadata(kind: str, parent: Entity, parent_label: str, metadata: dict, user) -> Entity:
    """Create a ``kind`` entity named ``metadata['name']`` in ``parent``'s family, linked from ``parent``.

    The caller has already validated and normalised ``metadata``. Either the entity, its
    current version 1 and the ``parent_label`` relationship all exist afterwards, or none do.
    """
    with transaction.atomic():
        entity = Entity.objects.create(
            family=parent.family,
            kind=kind,
            name=metadata['name'],
            created_by=user,
        )
        EntityVersion.objects.create(
            entity=entity,
            version=1,
            schema_version='v1',
            metadata=metadata,
            is_current=True,
            created_by=user,
            updated_by=user,
        )
        EntityRelationship.objects.create(
            source=parent,
            target=entity,
            label=parent_label,
            created_by=user,
        )
    return entity
