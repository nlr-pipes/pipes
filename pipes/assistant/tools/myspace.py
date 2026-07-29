from collections import defaultdict

from django.contrib.contenttypes.models import ContentType
from django.db.models import Prefetch, Q
from django.urls import reverse

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.domain.models import Entity, EntityRelationship, EntityVersion

# Reusable prefetch: loads only the current version per entity, stored as _current_versions.
_CURRENT_VERSION_PREFETCH = Prefetch(
    'versions',
    queryset=EntityVersion.objects.filter(is_current=True),
    to_attr='_current_versions',
)

# Same prefetch applied to relationship targets via the nested path.
_TARGET_CURRENT_VERSION_PREFETCH = Prefetch(
    'target__versions',
    queryset=EntityVersion.objects.filter(is_current=True),
    to_attr='_current_versions',
)


def _current_version(entity):
    versions = getattr(entity, '_current_versions', None)
    if versions is not None:
        return versions[0] if versions else None
    return entity.versions.filter(is_current=True).first()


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


def _accessible_project_runs(user, family='default'):
    run_ids = EntityRelationship.objects.filter(
        source__in=_accessible_projects(user, family=family), label='runs'
    ).values_list('target_id', flat=True)
    return Entity.objects.filter(pk__in=run_ids, kind='project_run')


def _accessible_models(user, family='default'):
    run_ids = EntityRelationship.objects.filter(
        source__in=_accessible_projects(user, family=family), label='runs'
    ).values_list('target_id', flat=True)
    model_ids = EntityRelationship.objects.filter(
        source_id__in=run_ids, label='requires'
    ).values_list('target_id', flat=True)
    return Entity.objects.filter(pk__in=model_ids, kind='model')


def _fmt_metadata(meta, indent=''):
    if not meta:
        return ''
    lines = []
    skip_empty = (None, '', [], {})
    for k, v in meta.items():
        if v in skip_empty:
            continue
        if isinstance(v, dict):
            nested = _fmt_metadata(v, indent + '  ')
            if nested:
                lines.append(f'{indent}{k}:')
                lines.append(nested)
        elif isinstance(v, list):
            if not v:
                continue
            if all(isinstance(i, (str, int, float)) for i in v):
                lines.append(f'{indent}{k}: {", ".join(str(i) for i in v)}')
            else:
                lines.append(f'{indent}{k}:')
                for item in v:
                    if isinstance(item, dict):
                        nested = _fmt_metadata(item, indent + '    ')
                        if nested:
                            lines.append(f'{indent}  -')
                            lines.append(nested)
                    else:
                        lines.append(f'{indent}  - {item}')
        else:
            lines.append(f'{indent}{k}: {v}')
    return '\n'.join(lines)


def _append_meta(lines, entity, section_label, indent='  ', child_indent='    '):
    version = _current_version(entity)
    if version and version.metadata:
        meta_str = _fmt_metadata(version.metadata)
        if meta_str:
            lines.append(f'\n{section_label}:')
            for line in meta_str.splitlines():
                lines.append(f'{indent}{line}')


def search_projects(user, query="", family='default'):
    """Return a text list of projects accessible to user, optionally filtered by query."""
    qs = _accessible_projects(user, family=family)
    if query:
        qs = qs.filter(
            Q(name__icontains=query) | Q(versions__metadata__title__icontains=query)
        ).distinct()
    # Single extra query for all current versions via prefetch — no N+1.
    projects = list(qs.prefetch_related(_CURRENT_VERSION_PREFETCH)[:20])
    if not projects:
        return "No accessible projects found."
    lines = []
    for p in projects:
        url = reverse('project_overview', kwargs={'pk': p.pk})
        version = _current_version(p)
        description = version.metadata.get('description', '') if version and version.metadata else ''
        entry = f'- <a href="{url}">{p.name}</a>'
        if description:
            entry += f': {description}'
        lines.append(entry)
    return "\n".join(lines)


def get_project_detail(user, project_name_or_pk, family='default'):
    """Return a full structured summary of a project including metadata, runs, and models."""
    base_qs = _accessible_projects(user, family=family).prefetch_related(_CURRENT_VERSION_PREFETCH)
    try:
        project = base_qs.filter(pk=int(project_name_or_pk)).first()
    except (ValueError, TypeError):
        project = base_qs.filter(name__icontains=project_name_or_pk).first()
    if not project:
        return f"Project '{project_name_or_pk}' not found or not accessible."

    url = reverse('project_overview', kwargs={'pk': project.pk})
    lines = [f'Project: <a href="{url}">{project.name}</a>']
    _append_meta(lines, project, 'Project Metadata')

    # 1 query for all run rels + run entities + their current versions.
    run_rels = list(
        EntityRelationship.objects.filter(source=project, label='runs')
        .select_related('target')
        .prefetch_related(_TARGET_CURRENT_VERSION_PREFETCH)
    )
    if not run_rels:
        return "\n".join(lines)

    lines.append('\nProject Runs:')
    run_ids = [r.target_id for r in run_rels]

    # 1 query for all model rels across all runs + their current versions.
    model_rels = list(
        EntityRelationship.objects.filter(source_id__in=run_ids, label='requires')
        .select_related('target')
        .prefetch_related(_TARGET_CURRENT_VERSION_PREFETCH)
    )
    models_by_run = defaultdict(list)
    for rel in model_rels:
        models_by_run[rel.source_id].append(rel.target)

    for rel in run_rels:
        run = rel.target
        run_url = reverse('project_run_detail', kwargs={'project_pk': project.pk, 'run_pk': run.pk})
        lines.append(f'  Run: <a href="{run_url}">{run.name}</a>')
        version = _current_version(run)
        if version and version.metadata:
            for line in _fmt_metadata(version.metadata).splitlines():
                lines.append(f'    {line}')
        for model in models_by_run.get(run.pk, []):
            model_url = reverse('project_model_detail', kwargs={'project_pk': project.pk, 'model_pk': model.pk})
            lines.append(f'    Model: <a href="{model_url}">{model.name}</a>')
            version = _current_version(model)
            if version and version.metadata:
                for line in _fmt_metadata(version.metadata).splitlines():
                    lines.append(f'      {line}')

    return "\n".join(lines)


def get_project_run_detail(user, run_name_or_pk, family='default'):
    """Return full details of a project run including metadata and its models with their metadata."""
    base_qs = _accessible_project_runs(user, family=family).prefetch_related(_CURRENT_VERSION_PREFETCH)
    try:
        run = base_qs.filter(pk=int(run_name_or_pk)).first()
    except (ValueError, TypeError):
        run = base_qs.filter(name__icontains=run_name_or_pk).first()
    if not run:
        return f"Project run '{run_name_or_pk}' not found or not accessible."

    # 1 query to walk up to parent project.
    parent_rel = (
        EntityRelationship.objects.filter(target=run, label='runs')
        .select_related('source')
        .first()
    )
    project = parent_rel.source if parent_rel else None
    project_pk = project.pk if project else '_'

    run_url = reverse('project_run_detail', kwargs={'project_pk': project_pk, 'run_pk': run.pk}) if project else '#'
    lines = [f'Project Run: <a href="{run_url}">{run.name}</a>']
    if project:
        project_url = reverse('project_overview', kwargs={'pk': project_pk})
        lines.append(f'Parent Project: <a href="{project_url}">{project.name}</a>')
    _append_meta(lines, run, 'Run Metadata')

    # 1 query for all models + their current versions.
    model_rels = list(
        EntityRelationship.objects.filter(source=run, label='requires')
        .select_related('target')
        .prefetch_related(_TARGET_CURRENT_VERSION_PREFETCH)
    )
    if model_rels:
        lines.append('\nModels:')
        for mrel in model_rels:
            model = mrel.target
            model_url = reverse('project_model_detail', kwargs={'project_pk': project_pk, 'model_pk': model.pk}) if project else '#'
            lines.append(f'  Model: <a href="{model_url}">{model.name}</a>')
            version = _current_version(model)
            if version and version.metadata:
                for line in _fmt_metadata(version.metadata).splitlines():
                    lines.append(f'    {line}')

    return "\n".join(lines)


def get_model_detail(user, model_name_or_pk, family='default'):
    """Return full details of a model including metadata and its model runs."""
    base_qs = _accessible_models(user, family=family).prefetch_related(_CURRENT_VERSION_PREFETCH)
    try:
        model = base_qs.filter(pk=int(model_name_or_pk)).first()
    except (ValueError, TypeError):
        model = base_qs.filter(name__icontains=model_name_or_pk).first()
    if not model:
        return f"Model '{model_name_or_pk}' not found or not accessible."

    # 2 queries to walk up: model → run → project.
    parent_rel = (
        EntityRelationship.objects.filter(target=model, label='requires')
        .select_related('source')
        .first()
    )
    run = parent_rel.source if parent_rel else None
    project = None
    if run:
        project_rel = (
            EntityRelationship.objects.filter(target=run, label='runs')
            .select_related('source')
            .first()
        )
        project = project_rel.source if project_rel else None
    project_pk = project.pk if project else '_'

    model_url = reverse('project_model_detail', kwargs={'project_pk': project_pk, 'model_pk': model.pk}) if project else '#'
    lines = [f'Model: <a href="{model_url}">{model.name}</a>']
    if run:
        run_url = reverse('project_run_detail', kwargs={'project_pk': project_pk, 'run_pk': run.pk}) if project else '#'
        lines.append(f'Parent Run: <a href="{run_url}">{run.name}</a>')
    if project:
        project_url = reverse('project_overview', kwargs={'pk': project_pk})
        lines.append(f'Parent Project: <a href="{project_url}">{project.name}</a>')
    _append_meta(lines, model, 'Model Metadata')

    # 1 query for all model runs + their current versions.
    model_run_rels = list(
        EntityRelationship.objects.filter(source=model, label='performs')
        .select_related('target')
        .prefetch_related(_TARGET_CURRENT_VERSION_PREFETCH)
    )
    if model_run_rels:
        lines.append('\nModel Runs:')
        for mrel in model_run_rels:
            mr = mrel.target
            mr_url = reverse('project_model_run_detail', kwargs={'project_pk': project_pk, 'model_pk': model.pk, 'run_pk': mr.pk}) if project else '#'
            lines.append(f'  Model Run: <a href="{mr_url}">{mr.name}</a>')
            version = _current_version(mr)
            if version and version.metadata:
                for line in _fmt_metadata(version.metadata).splitlines():
                    lines.append(f'    {line}')

    return "\n".join(lines)
