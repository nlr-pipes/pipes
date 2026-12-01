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
        # requires the model; each is resolved from the dataset's edges (lowest pk if several
        # qualify) and a missing link means the detail page could not resolve the dataset.
        self.model_run = (
            Entity.objects.filter(
                kind='model_run',
                outgoing_relationships__label='produced',
                outgoing_relationships__target=dataset,
            )
            .order_by('pk')
            .first()
        )
        if self.model_run is None:
            raise Http404('Dataset has no producing model run.')
        self.model = (
            downstream(self.project)
            .filter(
                kind='model',
                outgoing_relationships__label='performs',
                outgoing_relationships__target=self.model_run,
            )
            .order_by('pk')
            .first()
        )
        if self.model is None:
            raise Http404('Dataset has no model in this project.')
        self.project_run = (
            downstream(self.project)
            .filter(
                kind='project_run',
                outgoing_relationships__label='requires',
                outgoing_relationships__target=self.model,
            )
            .order_by('pk')
            .first()
        )
        if self.project_run is None:
            raise Http404('Dataset has no project run in this project.')
        return dataset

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
            ('MyProject', reverse('myproject')),
            (get_kind_label(project.family, project.kind, plural=True), reverse('project_list')),
            (f'{project_label}[{project.pk}]', reverse('project_overview', args=[project.pk])),
            (
                get_kind_label(entity.family, entity.kind, plural=True),
                reverse('project_dataset_list', args=[project.pk]),
            ),
            (f'{self.label}[{entity.pk}]', self._detail_url(entity)),
            ('Update', None),
        ]
