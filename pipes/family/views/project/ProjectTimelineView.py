from datetime import date

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity, EntityRelationship, EntityVersion


class ProjectTimelineView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        entity = get_object_or_404(Entity, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, entity, min_level=1):
            raise PermissionDenied

        project_meta = entity.current_version.metadata if entity.current_version else {}

        run_entities = list(
            Entity.objects.filter(
                incoming_relationships__source=entity,
                incoming_relationships__label='runs',
            ).prefetch_related(
                Prefetch(
                    'versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions',
                )
            ).order_by('name')
        )

        model_rels = EntityRelationship.objects.filter(
            source__in=run_entities,
            label='requires',
        ).prefetch_related(
            Prefetch(
                'target__versions',
                queryset=EntityVersion.objects.filter(is_current=True),
                to_attr='current_versions',
            )
        ).select_related('target')

        models_by_run = {}
        for rel in model_rels:
            models_by_run.setdefault(rel.source_id, []).append(rel.target)

        run_names = {
            run.pk: (run.current_versions[0].metadata.get('name', run.name)
                     if run.current_versions else run.name)
            for run in run_entities
        }

        tasks = []

        p_start = (project_meta.get('scheduled_start') or '')[:10]
        p_end = (project_meta.get('scheduled_end') or '')[:10]
        if p_start and p_end:
            tasks.append({
                'id': f'project-{entity.pk}',
                'name': f'[Project] {project_meta.get("name", entity.name)}',
                'start': p_start,
                'end': p_end,
                'progress': 0,
                'custom_class': 'gantt-bar-project',
                'description': project_meta.get('description', ''),
            })

        today = date.today().isoformat()
        milestones = sorted(
            [
                {
                    'name': ms.get('name', ''),
                    'date': (ms.get('date') or '')[:10],
                    'description': ms.get('description', ''),
                    'is_past': (ms.get('date') or '')[:10] < today,
                }
                for ms in project_meta.get('milestones', [])
                if (ms.get('date') or '')[:10]
            ],
            key=lambda m: m['date'],
        )

        # Milestones: below project bar, above project runs
        project_task_id = f'project-{entity.pk}' if p_start and p_end else None
        for ms in milestones:
            task = {
                'id': f'milestone-{ms["date"]}-{ms["name"]}',
                'name': f'◆ [Project Milestone] {ms["name"]}',
                'start': ms['date'],
                'end': ms['date'],
                'progress': 0,
                'custom_class': 'gantt-bar-milestone',
                'description': ms['description'],
            }
            if project_task_id:
                task['dependencies'] = project_task_id
            tasks.append(task)

        for run in run_entities:
            meta = run.current_versions[0].metadata if run.current_versions else {}
            r_start = (meta.get('scheduled_start') or '')[:10]
            r_end = (meta.get('scheduled_end') or '')[:10]
            if r_start and r_end:
                tasks.append({
                    'id': f'run-{run.pk}',
                    'name': f'[Project Run] {meta.get("name", run.name)}',
                    'start': r_start,
                    'end': r_end,
                    'progress': 0,
                    'custom_class': 'gantt-bar-run',
                    'description': meta.get('description', ''),
                })

            for model in models_by_run.get(run.pk, []):
                m_meta = model.current_versions[0].metadata if model.current_versions else {}
                m_start = (m_meta.get('scheduled_start') or '')[:10]
                m_end = (m_meta.get('scheduled_end') or '')[:10]
                if m_start and m_end:
                    model_name = m_meta.get('name', model.name)
                    tasks.append({
                        'id': f'model-{model.pk}',
                        'name': f'[Model] {model_name}',
                        'start': m_start,
                        'end': m_end,
                        'progress': 0,
                        'custom_class': 'gantt-bar-model',
                        'dependencies': f'run-{run.pk}',
                        'description': m_meta.get('description', ''),
                    })

        # Build unified schedule table: project, milestones, runs, models
        schedule_rows = []

        if p_start:
            schedule_rows.append({
                'kind': 'Project',
                'name': project_meta.get('name', entity.name),
                'start': p_start,
                'end': p_end,
                'description': project_meta.get('description', ''),
                'is_past': p_end < today if p_end else False,
            })

        for ms in milestones:
            schedule_rows.append({
                'kind': 'Milestone',
                'name': ms['name'],
                'start': ms['date'],
                'end': ms['date'],
                'description': ms['description'],
                'is_past': ms['is_past'],
            })

        for run in run_entities:
            meta = run.current_versions[0].metadata if run.current_versions else {}
            r_start = (meta.get('scheduled_start') or '')[:10]
            r_end = (meta.get('scheduled_end') or '')[:10]
            schedule_rows.append({
                'kind': 'Project Run',
                'name': meta.get('name', run.name),
                'start': r_start,
                'end': r_end,
                'description': meta.get('description', ''),
                'is_past': r_end < today if r_end else False,
            })
            for model in models_by_run.get(run.pk, []):
                m_meta = model.current_versions[0].metadata if model.current_versions else {}
                m_start = (m_meta.get('scheduled_start') or '')[:10]
                m_end = (m_meta.get('scheduled_end') or '')[:10]
                schedule_rows.append({
                    'kind': 'Model',
                    'name': m_meta.get('name', model.name),
                    'start': m_start,
                    'end': m_end,
                    'description': m_meta.get('description', ''),
                    'is_past': m_end < today if m_end else False,
                })

        return render(request, 'project/project-timeline.html', {
            'entity': entity,
            'family': entity.family,
            'kind': entity.kind,
            'list_url': reverse('project_list'),
            'tasks': tasks,
            'has_data': bool(tasks),
            'milestones': milestones,
            'schedule_rows': schedule_rows,
        })
