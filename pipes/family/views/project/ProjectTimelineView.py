import json

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.models import Entity, EntityVersion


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

        tasks = []

        # Project bar
        p_start = project_meta.get('scheduled_start', '')[:10]
        p_end = project_meta.get('scheduled_end', '')[:10]
        if p_start and p_end:
            tasks.append({
                'id': f'project-{entity.pk}',
                'name': project_meta.get('name', entity.name),
                'start': p_start,
                'end': p_end,
                'progress': 0,
                'custom_class': 'gantt-project',
            })

        # Project run bars — depend on the project bar
        for run in run_entities:
            meta = run.current_versions[0].metadata if run.current_versions else {}
            r_start = (meta.get('scheduled_start') or '')[:10]
            r_end = (meta.get('scheduled_end') or '')[:10]
            if r_start and r_end:
                tasks.append({
                    'id': f'run-{run.pk}',
                    'name': meta.get('name', run.name),
                    'start': r_start,
                    'end': r_end,
                    'progress': 0,
                    'dependencies': f'project-{entity.pk}',
                    'custom_class': 'gantt-run',
                })

        # Milestones as single-day tasks
        for ms in project_meta.get('milestones', []):
            date = (ms.get('date') or '')[:10]
            if date:
                tasks.append({
                    'id': f'ms-{date}-{ms.get("name", "")}',
                    'name': ms.get('name', ''),
                    'start': date,
                    'end': date,
                    'progress': 100,
                    'custom_class': 'gantt-milestone',
                })

        return render(request, 'project/project-timeline.html', {
            'entity': entity,
            'family': entity.family,
            'kind': entity.kind,
            'list_url': reverse('project_list'),
            'tasks_json': json.dumps(tasks),
            'has_data': bool(tasks),
        })
