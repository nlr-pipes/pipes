"""Read-only project tools for the assistant.

Every entity a tool returns comes from `pipes.assistant.helpers.scope`, which
reaches data only through projects the user holds a role on (the rule the project
pages apply). A tool never queries `Entity` on its own, and a child is only shown
below a parent the user can already see.
"""
from html import escape

from django.db.models import Prefetch, Q
from django.urls import reverse

from pipes.assistant.helpers.format import cap as _cap, fmt_metadata as _fmt_metadata, link as _link
from pipes.assistant.helpers.scope import (
    accessible_projects, find_visible, owning_chain, owning_chains, visible_entities,
)
from pipes.domain.helpers.stage import STAGE_LABELS, stages_for
from pipes.domain.models import EntityRelationship, EntityVersion

SEARCH_LIMIT = 20

# Kinds `search_project_entities` can list below a project.
SEARCHABLE_KINDS = ('project_run', 'model', 'model_run', 'dataset', 'task', 'team')

_CURRENT_VERSION_PREFETCH = Prefetch(
    'versions',
    queryset=EntityVersion.objects.filter(is_current=True),
    to_attr='_current_versions',
)

_TARGET_CURRENT_VERSION_PREFETCH = Prefetch(
    'target__versions',
    queryset=EntityVersion.objects.filter(is_current=True),
    to_attr='_current_versions',
)

_DEFAULT_LABELS = {
    'project': 'Project', 'project_run': 'Project Run', 'model': 'Model',
    'model_run': 'Model Run', 'dataset': 'Dataset', 'task': 'Task', 'team': 'Team',
}


def _current_version(entity):
    versions = getattr(entity, '_current_versions', None)
    if versions is not None:
        return versions[0] if versions else None
    return entity.versions.filter(is_current=True).first()


def _append_meta(lines, entity, section_label, indent='  '):
    version = _current_version(entity)
    if version and version.metadata:
        meta_str = _fmt_metadata(version.metadata)
        if meta_str:
            lines.append(f'\n{section_label}:')
            for line in meta_str.splitlines():
                lines.append(f'{indent}{line}')


def _append_indented_meta(lines, entity, indent):
    version = _current_version(entity)
    if version and version.metadata:
        for line in _fmt_metadata(version.metadata).splitlines():
            lines.append(f'{indent}{line}')


def _stage_text(stage_by_pk, entity):
    stage = stage_by_pk.get(entity.pk)
    return STAGE_LABELS.get(stage) if stage else None


def entity_url(chain, kind):
    """Page of the `kind` entity in `chain` (from `owning_chains`), or None if a link is missing."""
    project = chain.get('project')
    node = chain.get(kind)
    if project is None or node is None:
        return None
    try:
        if kind == 'project':
            return reverse('project_overview', kwargs={'pk': node.pk})
        if kind == 'project_run':
            return reverse('project_run_detail', kwargs={'project_pk': project.pk, 'run_pk': node.pk})
        if kind == 'model':
            return reverse('project_model_detail', kwargs={'project_pk': project.pk, 'model_pk': node.pk})
        if kind == 'model_run':
            return reverse('project_model_run_detail', kwargs={
                'project_pk': project.pk, 'model_pk': chain['model'].pk, 'run_pk': node.pk})
        if kind == 'dataset':
            return reverse('project_dataset_detail', kwargs={
                'project_pk': project.pk, 'run_pk': chain['project_run'].pk,
                'model_pk': chain['model'].pk, 'model_run_pk': chain['model_run'].pk,
                'ds_pk': node.pk})
        if kind == 'task':
            return reverse('project_task_detail', kwargs={'project_pk': project.pk, 'task_pk': node.pk})
        if kind == 'team':
            return reverse('project_team_detail', kwargs={'project_pk': project.pk, 'team_pk': node.pk})
    except KeyError:
        return None
    return None


def _entity_link(chain, kind):
    node = chain[kind]
    url = entity_url(chain, kind)
    return _link(url, node.name) if url else escape(node.name)


def _child_chain(chain, child):
    """`chain` extended with `child` (a child shown below the last node of the chain)."""
    extended = dict(chain)
    extended[child.kind] = child
    return extended


def _children(parent, label):
    return list(
        EntityRelationship.objects.filter(source=parent, label=label)
        .select_related('target')
        .prefetch_related(_TARGET_CURRENT_VERSION_PREFETCH)
        .order_by('target__name', 'target_id')
    )


def _not_found(label, what):
    return f"{label} '{what}' not found or not accessible."


def _with_stage(line, stage_text):
    return f'{line} — Stage: {stage_text}' if stage_text else line


def _text_match(query):
    """Name, or the current version's title or description, contains `query`."""
    return (
        Q(name__icontains=query)
        | Q(versions__is_current=True, versions__metadata__title__icontains=query)
        | Q(versions__is_current=True, versions__metadata__description__icontains=query)
    )


def search_projects(user, query="", family='default'):
    """Return a text list of projects accessible to user, optionally filtered by query."""
    qs = accessible_projects(user, family=family)
    if query:
        qs = qs.filter(_text_match(query)).distinct()
    projects = list(qs.order_by('name', 'pk').prefetch_related(_CURRENT_VERSION_PREFETCH)[:SEARCH_LIMIT])
    if not projects:
        return "No accessible projects found."
    stages = stages_for(projects)
    lines = []
    for p in projects:
        url = reverse('project_overview', kwargs={'pk': p.pk})
        version = _current_version(p)
        description = version.metadata.get('description', '') if version and version.metadata else ''
        entry = _with_stage(f'- {_link(url, p.name)}', _stage_text(stages, p))
        if description:
            entry += f': {description}'
        lines.append(entry)
    return "\n".join(lines)


def search_project_entities(user, kind, query="", family='default'):
    """List project runs, models, model runs, datasets, tasks or teams the user can see."""
    if kind not in SEARCHABLE_KINDS:
        return f"Unsupported kind '{kind}'. Use one of: {', '.join(SEARCHABLE_KINDS)}."
    qs = visible_entities(user, family, kind)
    if query:
        qs = qs.filter(_text_match(query)).distinct()
    found = list(qs.order_by('name', 'pk')[:SEARCH_LIMIT])
    label = _DEFAULT_LABELS[kind]
    if not found:
        return f"No accessible {label.lower()}s found."
    chains = owning_chains(user, family, found)
    stages = stages_for(found)
    lines = []
    for entity in found:
        chain = chains.get(entity.pk)
        if chain is None:
            continue
        entry = _with_stage(f'- {_entity_link(chain, kind)}', _stage_text(stages, entity))
        entry += f' (project: {_entity_link(chain, "project")})'
        lines.append(entry)
    return "\n".join(lines) if lines else f"No accessible {label.lower()}s found."


def get_project_detail(user, project_name_or_pk, family='default'):
    """Return a full structured summary of a project: metadata, runs, models and teams."""
    project = find_visible(user, family, 'project', project_name_or_pk)
    if not project:
        return _not_found('Project', project_name_or_pk)

    stage = _stage_text(stages_for([project]), project)
    url = reverse('project_overview', kwargs={'pk': project.pk})
    lines = [_with_stage(f'Project: {_link(url, project.name)}', stage)]
    _append_meta(lines, project, 'Project Metadata')

    run_rels = _children(project, 'runs')
    if run_rels:
        lines.append('\nProject Runs:')
        runs = [r.target for r in run_rels]
        model_rels = list(
            EntityRelationship.objects.filter(source_id__in=[r.pk for r in runs], label='requires')
            .select_related('target')
            .prefetch_related(_TARGET_CURRENT_VERSION_PREFETCH)
            .order_by('target__name', 'target_id')
        )
        models_by_run = {}
        for rel in model_rels:
            models_by_run.setdefault(rel.source_id, []).append(rel.target)
        stages = stages_for(runs + [m for ms in models_by_run.values() for m in ms])
        for run in runs:
            run_url = reverse('project_run_detail', kwargs={'project_pk': project.pk, 'run_pk': run.pk})
            lines.append(_with_stage(f'  Run: {_link(run_url, run.name)}', _stage_text(stages, run)))
            _append_indented_meta(lines, run, '    ')
            for model in models_by_run.get(run.pk, []):
                model_url = reverse('project_model_detail',
                                    kwargs={'project_pk': project.pk, 'model_pk': model.pk})
                lines.append(_with_stage(f'    Model: {_link(model_url, model.name)}',
                                         _stage_text(stages, model)))
                _append_indented_meta(lines, model, '      ')

    teams = [r.target for r in _children(project, '_contains') if r.target.kind == 'team']
    if teams:
        lines.append('\nTeams:')
        for team in teams:
            team_url = reverse('project_team_detail',
                               kwargs={'project_pk': project.pk, 'team_pk': team.pk})
            lines.append(f'  Team: {_link(team_url, team.name)}')
            _append_indented_meta(lines, team, '    ')

    return _cap("\n".join(lines))


def get_project_run_detail(user, run_name_or_pk, family='default'):
    """Return a project run's metadata and its models with their metadata."""
    run = find_visible(user, family, 'project_run', run_name_or_pk)
    chain = owning_chain(user, family, run) if run else None
    if not run or chain is None:
        return _not_found('Project run', run_name_or_pk)

    model_rels = _children(run, 'requires')
    stages = stages_for([run] + [r.target for r in model_rels])
    lines = [_with_stage(f'Project Run: {_entity_link(chain, "project_run")}',
                         _stage_text(stages, run))]
    lines.append(f'Parent Project: {_entity_link(chain, "project")}')
    _append_meta(lines, run, 'Run Metadata')

    if model_rels:
        lines.append('\nModels:')
        for rel in model_rels:
            model = rel.target
            model_chain = _child_chain(chain, model)
            lines.append(_with_stage(f'  Model: {_entity_link(model_chain, "model")}',
                                     _stage_text(stages, model)))
            _append_indented_meta(lines, model, '    ')

    return _cap("\n".join(lines))


def get_model_detail(user, model_name_or_pk, family='default'):
    """Return a model's metadata, affiliated team and model runs."""
    model = find_visible(user, family, 'model', model_name_or_pk)
    chain = owning_chain(user, family, model) if model else None
    if not model or chain is None:
        return _not_found('Model', model_name_or_pk)

    run_rels = _children(model, 'performs')
    stages = stages_for([model] + [r.target for r in run_rels])
    lines = [_with_stage(f'Model: {_entity_link(chain, "model")}', _stage_text(stages, model))]
    if 'project_run' in chain:
        lines.append(f'Parent Run: {_entity_link(chain, "project_run")}')
    lines.append(f'Parent Project: {_entity_link(chain, "project")}')
    _append_meta(lines, model, 'Model Metadata')

    team_rel = (
        EntityRelationship.objects.filter(target=model, label='affiliated', source__kind='team')
        .select_related('source').first()
    )
    if team_rel is not None:
        # A team is shown only when it belongs to the same project the model was reached through.
        team_chain = owning_chain(user, family, team_rel.source)
        if team_chain is not None and team_chain['project'].pk == chain['project'].pk:
            lines.append(f'\nAffiliated Team: {_entity_link(team_chain, "team")}')

    if run_rels:
        lines.append('\nModel Runs:')
        for rel in run_rels:
            mr = rel.target
            mr_chain = _child_chain(chain, mr)
            lines.append(_with_stage(f'  Model Run: {_entity_link(mr_chain, "model_run")}',
                                     _stage_text(stages, mr)))
            _append_indented_meta(lines, mr, '    ')

    return _cap("\n".join(lines))


def get_model_run_detail(user, model_run_name_or_pk, family='default'):
    """Return a model run's metadata and the datasets it produced."""
    model_run = find_visible(user, family, 'model_run', model_run_name_or_pk)
    chain = owning_chain(user, family, model_run) if model_run else None
    if not model_run or chain is None:
        return _not_found('Model run', model_run_name_or_pk)

    dataset_rels = _children(model_run, 'produced')
    stages = stages_for([model_run] + [r.target for r in dataset_rels])
    lines = [_with_stage(f'Model Run: {_entity_link(chain, "model_run")}',
                         _stage_text(stages, model_run))]
    if 'model' in chain:
        lines.append(f'Parent Model: {_entity_link(chain, "model")}')
    if 'project_run' in chain:
        lines.append(f'Parent Run: {_entity_link(chain, "project_run")}')
    lines.append(f'Parent Project: {_entity_link(chain, "project")}')
    _append_meta(lines, model_run, 'Model Run Metadata')

    if dataset_rels:
        lines.append('\nDatasets:')
        for rel in dataset_rels:
            ds = rel.target
            ds_chain = _child_chain(chain, ds)
            lines.append(_with_stage(f'  Dataset: {_entity_link(ds_chain, "dataset")}',
                                     _stage_text(stages, ds)))
            _append_indented_meta(lines, ds, '    ')

    return _cap("\n".join(lines))


def get_dataset_detail(user, dataset_name_or_pk, family='default'):
    """Return a dataset's metadata, where it comes from and the tasks that use it."""
    dataset = find_visible(user, family, 'dataset', dataset_name_or_pk)
    chain = owning_chain(user, family, dataset) if dataset else None
    if not dataset or chain is None:
        return _not_found('Dataset', dataset_name_or_pk)

    task_rels = _children(dataset, 'used')
    stages = stages_for([dataset] + [r.target for r in task_rels])
    lines = [_with_stage(f'Dataset: {_entity_link(chain, "dataset")}', _stage_text(stages, dataset))]
    for kind, label in (('model_run', 'Model Run'), ('model', 'Model'),
                        ('project_run', 'Project Run'), ('project', 'Project')):
        if kind in chain:
            lines.append(f'{label}: {_entity_link(chain, kind)}')
    _append_meta(lines, dataset, 'Dataset Metadata')

    if task_rels:
        lines.append('\nTasks:')
        for rel in task_rels:
            task = rel.target
            task_chain = _child_chain(chain, task)
            lines.append(_with_stage(f'  Task: {_entity_link(task_chain, "task")}',
                                     _stage_text(stages, task)))
            _append_indented_meta(lines, task, '    ')

    return _cap("\n".join(lines))


def get_task_detail(user, task_name_or_pk, family='default'):
    """Return a task's metadata (status, assignee, steps) and where it sits in the project."""
    task = find_visible(user, family, 'task', task_name_or_pk)
    chain = owning_chain(user, family, task) if task else None
    if not task or chain is None:
        return _not_found('Task', task_name_or_pk)

    stages = stages_for([task])
    lines = [_with_stage(f'Task: {_entity_link(chain, "task")}', _stage_text(stages, task))]
    for kind, label in (('dataset', 'Dataset'), ('model_run', 'Model Run'), ('model', 'Model'),
                        ('project_run', 'Project Run'), ('project', 'Project')):
        if kind in chain:
            lines.append(f'{label}: {_entity_link(chain, kind)}')
    _append_meta(lines, task, 'Task Metadata')

    return _cap("\n".join(lines))
