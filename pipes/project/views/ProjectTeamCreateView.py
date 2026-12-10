from django.shortcuts import get_object_or_404
from django.urls import reverse

from pipes.domain.models import Entity
from pipes.domain.views.EntityCreateBaseView import EntityCreateBaseView
from pipes.family.utils import get_kind_label


class ProjectTeamCreateView(EntityCreateBaseView):
    kind = 'team'
    template_name = 'entity-create.html'
    parent_label = '_contains'

    def get_parent(self, request, **kwargs):
        return get_object_or_404(Entity, pk=kwargs['pk'], kind='project')

    def get_success_url(self, entity):
        return reverse('project_team_detail', args=[self.parent.pk, entity.pk])

    def get_cancel_url(self, parent):
        return reverse('project_team_list', args=[parent.pk])

    def get_breadcrumbs(self, parent):
        project_label = get_kind_label(parent.family, parent.kind)
        return [
            ('Project Space', reverse('project_space')),
            (get_kind_label(parent.family, parent.kind, plural=True), reverse('project_list')),
            (f'{project_label} [{parent.name}]', reverse('project_overview', args=[parent.pk])),
            (
                get_kind_label(parent.family, self.kind, plural=True),
                reverse('project_team_list', args=[parent.pk]),
            ),
            (f'New {self.label}', None),
        ]
