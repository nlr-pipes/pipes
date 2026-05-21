from .models import EntityRelationship, EntityVersion


def serialize_diagram(diagram) -> dict:
    entity_ids = list(diagram.entities.values_list('id', flat=True))
    if not entity_ids:
        return {'nodes': [], 'edges': []}

    versions = EntityVersion.objects.filter(
        entity_id__in=entity_ids,
        is_current=True,
    ).select_related('entity')

    relationships = EntityRelationship.objects.filter(
        source_id__in=entity_ids,
        target_id__in=entity_ids,
    ).values()

    layout = diagram.layout

    nodes = [
        {
            'id': str(v.entity_id),
            'type': v.entity.kind,
            'position': {
                'x': layout.get('nodes', {}).get(str(v.entity_id), {}).get('x', 0),
                'y': layout.get('nodes', {}).get(str(v.entity_id), {}).get('y', 0),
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
            **layout.get('edges', {}).get(str(r['id']), {}),
        }
        for r in relationships
    ]

    return {'nodes': nodes, 'edges': edges}
