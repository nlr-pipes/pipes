from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse

from pipes.domain.models import Entity
from pipes.domain.utils import downstream
from pipes.domain.views.EntityUpdateBaseView import EntityUpdateBaseView
from pipes.family.utils import get_kind_label


class ProjectDatasetUpdateView(EntityUpdateBaseView):
    kind = 'dataset'
    template_name = 'entity-update.html'
    embed_template_name = 'entity-update-embed.html'

    def get_entity(self, request, **kwargs):
        self.project = get_object_or_404(Entity, pk=kwargs['project_pk'], kind='project')
        dataset = get_object_or_404(
            downstream(self.project).filter(kind='dataset'),
            pk=kwargs['dataset_pk'],
        )
        # The detail route carries the producing model run, its model and a project run that
        # requires the model. Every link is resolved inside the URL project: the lowest-pk
        # producer whose chain (performs -> model, requires -> project run) resolves wins, and a
        # dataset with no such chain has no detail page to return to.
        in_project = downstream(self.project)
        producers = in_project.filter(
            kind='model_run',
            outgoing_relationships__label='produced',
            outgoing_relationships__target=dataset,
        ).order_by('pk').distinct()
        for model_run in producers:
            models = in_project.filter(
                kind='model',
                outgoing_relationships__label='performs',
                outgoing_relationships__target=model_run,
            ).order_by('pk').distinct()
            for model in models:
                project_run = (
                    in_project.filter(
                        kind='project_run',
                        outgoing_relationships__label='requires',
                        outgoing_relationships__target=model,
                    )
                    .order_by('pk')
                    .first()
                )
                if project_run is not None:
                    self.model_run, self.model, self.project_run = model_run, model, project_run
                    return dataset
        raise Http404('Dataset has no producing model run chain in this project.')

    def get_sidebar_entity(self, entity):
        return self.project

    def _detail_url(self, entity):
        return reverse(
            'project_dataset_detail',
            args=[self.project.pk, self.project_run.pk, self.model.pk, self.model_run.pk, entity.pk],
        )

    def get_success_url(self, entity):
        return self._detail_url(entity)

    def get_cancel_url(self, entity):
        return self._detail_url(entity)

    def get_breadcrumbs(self, entity):
        project = self.project
        project_label = get_kind_label(project.family, project.kind)
        return [
            ('Project Space', reverse('project_space')),
            (get_kind_label(project.family, project.kind, plural=True), reverse('project_list')),
            (f'{project_label} [{project.name}]', reverse('project_overview', args=[project.pk])),
            (
                get_kind_label(entity.family, entity.kind, plural=True),
                reverse('project_dataset_list', args=[project.pk]),
            ),
            (f'{self.label} [{entity.name}]', self._detail_url(entity)),
            ('Update', None),
        ]
