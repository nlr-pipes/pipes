import logging

from pipes.domain.models import EntityRelationship, EntityVersion

logger = logging.getLogger(__name__)


def serialize_diagram(diagram) -> dict:
    entity_ids = list(diagram.entities.values_list('id', flat=True))
    if not entity_ids:
        return {'nodes': [], 'edges': []}

    versions = EntityVersion.objects.filter(
        entity_id__in=entity_ids,
        is_current=True,
    ).select_related('entity')

    versioned_ids = {v.entity_id for v in versions}
    missing = set(entity_ids) - versioned_ids
    if missing:
        logger.warning(
            "serialize_diagram: %d entities have no is_current=True version: %s",
            len(missing), missing,
        )

    relationships = EntityRelationship.objects.filter(
        source_id__in=entity_ids,
        target_id__in=entity_ids,
    ).values('id', 'source_id', 'target_id', 'label')

    stored = diagram.data
    nodes_layout = stored.get('nodes', {}) if stored else {}
    edges_layout = stored.get('edges', {}) if stored else {}

    nodes = [
        {
            'id': str(v.entity_id),
            'type': v.entity.kind,
            'position': {
                'x': nodes_layout.get(str(v.entity_id), {}).get('x', 0),
                'y': nodes_layout.get(str(v.entity_id), {}).get('y', 0),
            },
            'data': {**v.metadata, '_version': v.version},
        }
        for v in versions
    ]

    edges = [
        {
            'id': str(r['id']),
            'source': str(r['source_id']),
            'target': str(r['target_id']),
            'label': r['label'],
            **edges_layout.get(str(r['id']), {}),
        }
        for r in relationships
    ]

    return {'nodes': nodes, 'edges': edges}
