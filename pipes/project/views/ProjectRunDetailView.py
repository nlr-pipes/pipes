from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from django.views.generic import TemplateView

from pipes.access.utils import user_has_role_on_object
from pipes.diagram.models import DiagramRecord
from pipes.domain.helpers.stage import stage_context
from pipes.domain.models import Entity, EntityVersion
from pipes.domain.utils import downstream
from django.db.models import Prefetch


class ProjectRunDetailView(LoginRequiredMixin, TemplateView):
    template_name = 'project-run-detail.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        project = get_object_or_404(Entity, pk=self.kwargs['project_pk'])

        if not self.request.user.is_superuser and not user_has_role_on_object(
            self.request.user, project, min_level=1
        ):
            raise PermissionDenied

        run = get_object_or_404(
            downstream(project).filter(kind='project_run'),
            pk=self.kwargs['run_pk'],
        )

        diagram = run.anchored_diagrams.filter(view='pipeline').first()
        if not diagram:
            diagram = DiagramRecord.objects.create(
                name=f"{run.name} — Project Run",
                family=run.family,
                anchor=run,
                view='pipeline',
                created_by=self.request.user,
            )

        # Build downstream entity list for delete confirmation modal
        downstream_entities = list(
            downstream(run)
            .prefetch_related(
                Prefetch('versions',
                    queryset=EntityVersion.objects.filter(is_current=True),
                    to_attr='current_versions')
            )
        )
        downstream_by_kind = {}
        for d in downstream_entities:
            name = d.current_versions[0].metadata.get('name', d.name) if d.current_versions else d.name
            downstream_by_kind.setdefault(d.kind, []).append(name)

        context['entity'] = project
        context['run_entity'] = run
        context.update(stage_context(run))
        context['diagram'] = diagram
        context['downstream_by_kind'] = downstream_by_kind
        context['is_contributor'] = self.request.user.is_superuser or user_has_role_on_object(self.request.user, project, min_level=2)
        context['is_editor'] = self.request.user.is_superuser or user_has_role_on_object(self.request.user, project, min_level=3)
        context['is_admin'] = self.request.user.is_superuser or user_has_role_on_object(self.request.user, project, min_level=5)
        return context
