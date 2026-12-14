"""Who may see what: the single access scope every assistant tool reads through.

Project data is reached only through a project the user holds a role on (a
`UserResourceBinding`, or a `GroupResourceBinding` through a membership), the
same rule the project pages apply (`user_has_role_on_object(user, project, 1)`
and `downstream(project)`). Everything below a project (run, model, model run,
dataset, task, team) is visible exactly when its owning project is. A tool
never queries `Entity` directly: it asks this module for the visible
entities, so a missing check cannot leak data.
"""
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.domain.models import Entity, EntityRelationship

# Edges from a parent to what it owns, project down to task (`_contains` holds a team).
PARENT_LABELS = ('runs', 'requires', 'performs', 'produced', 'used', '_contains')


def can_use_assistant_data(user):
    """Only an authenticated, active account reads project data."""
    return bool(
        getattr(user, 'pk', None)
        and getattr(user, 'is_authenticated', False)
        and getattr(user, 'is_active', True)
    )


def is_superuser(user):
    return can_use_assistant_data(user) and bool(getattr(user, 'is_superuser', False))


def accessible_projects(user, family):
    """Projects of `family` the user holds a role on (every project for a superuser)."""
    if not can_use_assistant_data(user):
        return Entity.objects.none()
    qs = Entity.objects.filter(kind='project', family=family)
    if is_superuser(user):
        return qs
    ct = ContentType.objects.get_for_model(Entity)
    direct = UserResourceBinding.objects.filter(
        user=user, content_type=ct).values('object_id')
    via_group = GroupResourceBinding.objects.filter(
        content_type=ct, group__memberships__user=user).values('object_id')
    return qs.filter(Q(pk__in=direct) | Q(pk__in=via_group)).distinct()


def bound_objects_q(user, model):
    """A `Q` on `pk` for the `model` rows the user holds a role on, directly or through a group.

    Not for superusers: callers decide that first with `is_superuser`."""
    ct = ContentType.objects.get_for_model(model)
    direct = UserResourceBinding.objects.filter(
        user=user, content_type=ct).values('object_id')
    via_group = GroupResourceBinding.objects.filter(
        content_type=ct, group__memberships__user=user).values('object_id')
    return Q(pk__in=direct) | Q(pk__in=via_group)


def _owned_ids(project_ids):
    """Ids of everything below `project_ids`, found level by level (a few queries,
    however many entities there are). Cycle-safe."""
    seen = set()
    frontier = set(project_ids)
    while frontier:
        children = set(
            EntityRelationship.objects.filter(
                source_id__in=frontier, label__in=PARENT_LABELS,
            ).values_list('target_id', flat=True)
        ) - seen - set(project_ids)
        seen |= children
        frontier = children
    return seen


def visible_entities(user, family, kind):
    """Entities of `kind` the user may read, scoped through their accessible projects."""
    projects = accessible_projects(user, family)
    if kind == 'project':
        return projects
    if not can_use_assistant_data(user):
        return Entity.objects.none()
    if is_superuser(user):
        return Entity.objects.filter(kind=kind, family=family)
    ids = _owned_ids(list(projects.values_list('pk', flat=True)))
    return Entity.objects.filter(pk__in=ids, kind=kind, family=family)


def find_visible(user, family, kind, name_or_pk):
    """One visible entity by primary key or by (partial) name, else None.

    An exact name wins over a partial one, so asking for "Model A" never returns
    "Model A2" when both exist."""
    qs = visible_entities(user, family, kind)
    try:
        return qs.filter(pk=int(name_or_pk)).first()
    except (TypeError, ValueError):
        pass
    text = str(name_or_pk or '').strip()
    if not text:
        return None
    return qs.filter(name__iexact=text).first() or qs.filter(name__icontains=text).order_by('name', 'pk').first()


def owning_chains(user, family, entities):
    """For each entity, its ancestors up to an accessible project, as {pk: {kind: entity}}.

    An entity whose owner is not an accessible project is absent from the result.
    Only parents whose path reaches a project the user can access are followed, so a
    node shared with a project the user cannot open never reveals that project.
    One query per level of the graph, however many entities are asked about."""
    entities = list(entities)
    accessible = set(accessible_projects(user, family).values_list('pk', flat=True))
    if not accessible or not entities:
        return {}
    nodes = {e.pk: e for e in entities}
    parents = {}
    frontier = set(nodes)
    walked = set()
    while frontier:
        walked |= frontier
        rels = list(
            EntityRelationship.objects.filter(
                target_id__in=frontier, label__in=PARENT_LABELS,
            ).select_related('source')
        )
        frontier = set()
        for rel in rels:
            parents.setdefault(rel.target_id, []).append(rel.source_id)
            nodes.setdefault(rel.source_id, rel.source)
            if rel.source_id not in walked:
                frontier.add(rel.source_id)

    memo = {}

    def reaches(pk, trail=()):
        if pk in memo:
            return memo[pk]
        if pk in trail:
            return False
        ok = (nodes[pk].kind == 'project' and pk in accessible) or any(
            reaches(p, trail + (pk,)) for p in parents.get(pk, [])
        )
        memo[pk] = ok
        return ok

    result = {}
    for entity in entities:
        if not reaches(entity.pk):
            continue
        chain = {}
        current = entity.pk
        while True:
            node = nodes[current]
            chain[node.kind] = node
            if node.kind == 'project':
                break
            current = min(p for p in parents[current] if reaches(p))
        result[entity.pk] = chain
    return result


def owning_chain(user, family, entity):
    """`owning_chains` for one entity: {kind: entity} or None when no accessible project owns it."""
    return owning_chains(user, family, [entity]).get(entity.pk)
