from django.db import connection
from django.db.models import QuerySet

from .models import Entity


def downstream(entity: Entity) -> QuerySet:
    """Return all entities reachable FROM entity (children, grandchildren, etc.)."""
    sql = """
        WITH RECURSIVE downstream AS (
            SELECT target_id AS entity_id
            FROM pipes_domain_entity_relationship
            WHERE source_id = %s
            UNION ALL
            SELECT er.target_id
            FROM pipes_domain_entity_relationship er
            JOIN downstream d ON er.source_id = d.entity_id
        )
        SELECT id FROM pipes_domain_entity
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
            FROM pipes_domain_entity_relationship
            WHERE target_id = %s
            UNION ALL
            SELECT er.source_id
            FROM pipes_domain_entity_relationship er
            JOIN upstream u ON er.target_id = u.entity_id
        )
        SELECT id FROM pipes_domain_entity
        WHERE id IN (SELECT entity_id FROM upstream)
    """
    with connection.cursor() as cursor:
        cursor.execute(sql, [entity.pk])
        ids = [row[0] for row in cursor.fetchall()]
    return Entity.objects.filter(pk__in=ids)


def reachability_check(source: Entity, target: Entity) -> bool:
    """Returns True if source can already reach target — adding target→source would create a cycle."""
    sql = """
        WITH RECURSIVE downstream AS (
            SELECT target_id AS entity_id
            FROM pipes_domain_entity_relationship
            WHERE source_id = %s
            UNION ALL
            SELECT er.target_id
            FROM pipes_domain_entity_relationship er
            JOIN downstream d ON er.source_id = d.entity_id
        )
        SELECT 1 FROM downstream WHERE entity_id = %s LIMIT 1
    """
    with connection.cursor() as cursor:
        cursor.execute(sql, [source.pk, target.pk])
        return cursor.fetchone() is not None
