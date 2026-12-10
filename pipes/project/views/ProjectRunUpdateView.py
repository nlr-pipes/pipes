from django.shortcuts import get_object_or_404
from django.urls import reverse

from pipes.domain.models import Entity
from pipes.domain.utils import downstream
from pipes.domain.views.EntityUpdateBaseView import EntityUpdateBaseView
from pipes.family.utils import get_kind_label


class ProjectRunUpdateView(EntityUpdateBaseView):
    kind = 'project_run'
    template_name = 'entity-update.html'
    embed_template_name = 'entity-update-embed.html'

    def get_entity(self, request, **kwargs):
        self.project = get_object_or_404(Entity, pk=kwargs['project_pk'], kind='project')
        return get_object_or_404(
            downstream(self.project).filter(kind='project_run'),
            pk=kwargs['run_pk'],
        )

    def get_sidebar_entity(self, entity):
        return self.project

    def get_success_url(self, entity):
        return reverse('project_run_detail', args=[self.project.pk, entity.pk])

    def get_cancel_url(self, entity):
        return reverse('project_run_detail', args=[self.project.pk, entity.pk])

    def get_breadcrumbs(self, entity):
        project = self.project
        project_label = get_kind_label(project.family, project.kind)
        return [
            ('Project Space', reverse('project_space')),
            (get_kind_label(project.family, project.kind, plural=True), reverse('project_list')),
            (f'{project_label} [{project.name}]', reverse('project_overview', args=[project.pk])),
            (
                get_kind_label(entity.family, entity.kind, plural=True),
                reverse('project_run_list', args=[project.pk]),
            ),
            (
                f'{self.label} [{entity.name}]',
                reverse('project_run_detail', args=[project.pk, entity.pk]),
            ),
            ('Update', None),
        ]
