from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.db.models import QuerySet
from django.shortcuts import render

from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity


def downstream(entity: Entity) -> QuerySet:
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


def collaborators_context(request, entity):
    ct = ContentType.objects.get_for_model(Entity)

    group_bindings = list(GroupResourceBinding.objects.filter(
        content_type=ct, object_id=entity.pk
    ).select_related('group'))

    collaborator_rows = []
    seen = set()

    for ub in UserResourceBinding.objects.filter(
        content_type=ct, object_id=entity.pk
    ).select_related('user', 'role'):
        key = (ub.user_id, None)
        if key not in seen:
            seen.add(key)
            collaborator_rows.append({'user': ub.user, 'role': ub.role, 'group': None})

    bound_group_ids = [gb.group_id for gb in group_bindings]
    memberships_by_group = {}
    for m in GroupMembership.objects.filter(
        group_id__in=bound_group_ids
    ).select_related('user', 'role', 'group'):
        memberships_by_group.setdefault(m.group_id, []).append(m)

    for gb in group_bindings:
        for m in memberships_by_group.get(gb.group_id, []):
            key = (m.user_id, gb.group_id)
            if key not in seen:
                seen.add(key)
                collaborator_rows.append({'user': m.user, 'role': m.role, 'group': gb.group})

    collaborator_rows.sort(key=lambda r: (r['user'].email, r['group'].name if r['group'] else ''))

    return {
        'group_bindings': group_bindings,
        'collaborator_rows': collaborator_rows,
        'user_groups': AccessGroup.objects.filter(memberships__user=request.user).distinct(),
        'is_admin': user_has_role_on_object(request.user, entity, min_level=4),
        'creator': entity.created_by,
    }


def render_collaborators_partial(request, entity, error=None):
    ctx = collaborators_context(request, entity)
    ctx['entity'] = entity
    ctx['error'] = error
    return render(request, 'partials/entity-collaborators.html', ctx)
