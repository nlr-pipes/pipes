from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse

from pipes.domain.models import Entity
from pipes.domain.utils import downstream
from pipes.domain.views.EntityUpdateBaseView import EntityUpdateBaseView
from pipes.family.utils import get_kind_label


class ProjectModelRunUpdateView(EntityUpdateBaseView):
    kind = 'model_run'
    template_name = 'entity-update.html'
    embed_template_name = 'entity-update-embed.html'

    def get_entity(self, request, **kwargs):
        self.project = get_object_or_404(Entity, pk=kwargs['project_pk'], kind='project')
        model_run = get_object_or_404(
            downstream(self.project).filter(kind='model_run'),
            pk=kwargs['model_run_pk'],
        )
        # The detail route carries the owning model: the source of a `performs` edge into the run
        # that is itself one of this project's models (lowest pk if several qualify).
        self.model = (
            downstream(self.project)
            .filter(kind='model', outgoing_relationships__label='performs',
                    outgoing_relationships__target=model_run)
            .order_by('pk')
            .first()
        )
        if self.model is None:
            raise Http404('Model run has no owning model in this project.')
        return model_run

    def get_sidebar_entity(self, entity):
        return self.project

    def _detail_url(self, entity):
        return reverse(
            'project_model_run_detail', args=[self.project.pk, self.model.pk, entity.pk]
        )

    def get_success_url(self, entity):
        return self._detail_url(entity)

    def get_cancel_url(self, entity):
        return self._detail_url(entity)

    def get_breadcrumbs(self, entity):
        project = self.project
        model = self.model
        project_label = get_kind_label(project.family, project.kind)
        return [
            ('Project Space', reverse('project_space')),
            (get_kind_label(project.family, project.kind, plural=True), reverse('project_list')),
            (f'{project_label} [{project.name}]', reverse('project_overview', args=[project.pk])),
            (
                get_kind_label(model.family, model.kind, plural=True),
                reverse('project_model_list', args=[project.pk]),
            ),
            (
                f'{get_kind_label(model.family, model.kind)} [{model.name}]',
                reverse('project_model_detail', args=[project.pk, model.pk]),
            ),
            (f'{self.label} [{entity.name}]', self._detail_url(entity)),
            ('Update', None),
        ]
