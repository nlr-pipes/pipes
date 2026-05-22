from django.db import connection
from django.db.models import QuerySet

from .models import Entity


def downstream(entity: Entity) -> QuerySet:
    """Return all entities reachable FROM entity (children, grandchildren, etc.)."""
    sql = """
        WITH RECURSIVE downstream AS (
            SELECT target_id AS entity_id
            FROM pipes_domain_entity_relationships
            WHERE source_id = %s
            UNION ALL
            SELECT er.target_id
            FROM pipes_domain_entity_relationships er
            JOIN downstream d ON er.source_id = d.entity_id
        )
        SELECT id FROM pipes_domain_entities
        WHERE id IN (SELECT entity_id FROM downstream)
    """
    with connection.cursor() as cursor:
        cursor.execute(sql, [entity.pk])
        ids = [row[0] for row in cursor.fetchall()]
    return Entity.objects.filter(pk__in=ids)


def upstream(entity: Entity) -> QuerySet:
    """Return all entities that can reach entity (parents, grandparents, etc.)."""
    sql = """
        WITH RECURSIVE upstream AS (
            SELECT source_id AS entity_id
            FROM pipes_domain_entity_relationships
            WHERE target_id = %s
            UNION ALL
            SELECT er.source_id
            FROM pipes_domain_entity_relationships er
            JOIN upstream u ON er.target_id = u.entity_id
        )
        SELECT id FROM pipes_domain_entities
        WHERE id IN (SELECT entity_id FROM upstream)
    """
    with connection.cursor() as cursor:
        cursor.execute(sql, [entity.pk])
        ids = [row[0] for row in cursor.fetchall()]
    return Entity.objects.filter(pk__in=ids)


def ancestors_with_bindings(entity: Entity, user) -> QuerySet:
    """Returns entity + all ancestor entities that have a binding for the given user."""
    from django.contrib.contenttypes.models import ContentType
    from pipes.access.models import GroupResourceBinding, UserResourceBinding

    ancestor_ids = list(upstream(entity).values_list('pk', flat=True))
    ancestor_ids.append(entity.pk)

    entity_ct = ContentType.objects.get_for_model(Entity)

    user_bound_ids = list(
        UserResourceBinding.objects.filter(
            content_type=entity_ct,
            object_id__in=ancestor_ids,
            user=user,
        ).values_list('object_id', flat=True)
    )
    group_bound_ids = list(
        GroupResourceBinding.objects.filter(
            content_type=entity_ct,
            object_id__in=ancestor_ids,
            group__memberships__user=user,
        ).values_list('object_id', flat=True)
    )

    bound_ids = set(user_bound_ids + group_bound_ids)
    return Entity.objects.filter(pk__in=bound_ids)


def reachability_check(source: Entity, target: Entity) -> bool:
    """Returns True if source can already reach target — adding target→source would create a cycle."""
    sql = """
        WITH RECURSIVE downstream AS (
            SELECT target_id AS entity_id
            FROM pipes_domain_entity_relationships
            WHERE source_id = %s
            UNION ALL
            SELECT er.target_id
            FROM pipes_domain_entity_relationships er
            JOIN downstream d ON er.source_id = d.entity_id
        )
        SELECT 1 FROM downstream WHERE entity_id = %s LIMIT 1
    """
    with connection.cursor() as cursor:
        cursor.execute(sql, [source.pk, target.pk])
        return cursor.fetchone() is not None
