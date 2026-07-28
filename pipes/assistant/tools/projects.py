from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.domain.models import Entity, EntityRelationship


def _accessible_projects(user):
    if user.is_superuser:
        return Entity.objects.filter(kind='project')
    ct = ContentType.objects.get_for_model(Entity)
    direct_ids = UserResourceBinding.objects.filter(
        user=user, content_type=ct,
    ).values_list('object_id', flat=True)
    group_ids = GroupResourceBinding.objects.filter(
        content_type=ct,
        group__memberships__user=user,
    ).values_list('object_id', flat=True)
    return Entity.objects.filter(kind='project').filter(
        Q(pk__in=direct_ids) | Q(pk__in=group_ids)
    ).distinct()


def search_projects(user, query=""):
    """Return a text list of projects accessible to user, optionally filtered by query."""
    qs = _accessible_projects(user)
    if query:
        qs = qs.filter(
            Q(name__icontains=query) | Q(versions__metadata__title__icontains=query)
        ).distinct()
    if not qs.exists():
        return "No accessible projects found."
    lines = []
    for p in qs[:20]:
        lines.append(f"- {p.name} (pk={p.pk}, created={p.created_at.date()})")
    return "\n".join(lines)


def get_project_detail(user, project_name_or_pk):
    """Return a structured summary of a project and its hierarchy."""
    qs = _accessible_projects(user)
    try:
        pk = int(project_name_or_pk)
        project = qs.filter(pk=pk).first()
    except (ValueError, TypeError):
        project = qs.filter(name__icontains=project_name_or_pk).first()
    if not project:
        return f"Project '{project_name_or_pk}' not found or not accessible."
    lines = [f"Project: {project.name} (pk={project.pk})"]
    runs = EntityRelationship.objects.filter(
        source=project, label='runs'
    ).select_related('target')
    for rel in runs[:10]:
        run = rel.target
        lines.append(f"  Run: {run.name} (pk={run.pk})")
        models_ = EntityRelationship.objects.filter(
            source=run, label='requires'
        ).select_related('target')
        for mrel in models_[:5]:
            lines.append(f"    Model: {mrel.target.name} (pk={mrel.target.pk})")
    url = f"/project/{project.pk}/overview/"
    lines.append(f"URL: {url}")
    return "\n".join(lines)
