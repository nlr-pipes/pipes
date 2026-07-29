from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.domain.models import Entity, EntityRelationship


def _accessible_projects(user, family='default'):
    if user.is_superuser:
        return Entity.objects.filter(kind='project', family=family)
    ct = ContentType.objects.get_for_model(Entity)
    direct_ids = UserResourceBinding.objects.filter(
        user=user, content_type=ct,
    ).values_list('object_id', flat=True)
    group_ids = GroupResourceBinding.objects.filter(
        content_type=ct,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)
    return Entity.objects.filter(kind='project', family=family).filter(
        Q(pk__in=direct_ids) | Q(pk__in=group_ids)
    ).distinct()


def search_projects(user, query="", family='default'):
    """Return a text list of projects accessible to user, optionally filtered by query."""
    qs = _accessible_projects(user, family=family)
    if query:
        qs = qs.filter(
            Q(name__icontains=query) | Q(versions__metadata__title__icontains=query)
        ).distinct()
    if not qs.exists():
        return "No accessible projects found."
    lines = []
    for p in qs[:20]:
        url = f"/project/{p.pk}/overview/"
        lines.append(f'- <a href="{url}">{p.name}</a>')
    return "\n".join(lines)


def get_project_detail(user, project_name_or_pk, family='default'):
    """Return a structured summary of a project and its hierarchy."""
    qs = _accessible_projects(user, family=family)
    try:
        pk = int(project_name_or_pk)
        project = qs.filter(pk=pk).first()
    except (ValueError, TypeError):
        project = qs.filter(name__icontains=project_name_or_pk).first()
    if not project:
        return f"Project '{project_name_or_pk}' not found or not accessible."
    url = f"/project/{project.pk}/overview/"
    lines = [f'Project: <a href="{url}">{project.name}</a>']
    runs = EntityRelationship.objects.filter(
        source=project, label='runs'
    ).select_related('target')
    for rel in runs[:10]:
        run = rel.target
        run_url = f"/project/{project.pk}/runs/"
        lines.append(f'  Run: <a href="{run_url}">{run.name}</a>')
        models_ = EntityRelationship.objects.filter(
            source=run, label='requires'
        ).select_related('target')
        for mrel in models_[:5]:
            lines.append(f"    Model: {mrel.target.name}")
    return "\n".join(lines)
