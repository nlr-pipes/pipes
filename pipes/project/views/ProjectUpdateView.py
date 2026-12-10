from django.urls import reverse

from pipes.family.utils import get_kind_label
from pipes.domain.views.EntityUpdateBaseView import EntityUpdateBaseView


class ProjectUpdateView(EntityUpdateBaseView):
    kind = 'project'
    template_name = 'entity-update.html'
    embed_template_name = 'entity-update-embed.html'

    def get_success_url(self, entity):
        return reverse('project_overview', args=[entity.pk])

    def get_cancel_url(self, entity):
        return reverse('project_overview', args=[entity.pk])

    def get_breadcrumbs(self, entity):
        return [
            ('Project Space', reverse('project_space')),
            (get_kind_label(entity.family, entity.kind, plural=True), reverse('project_list')),
            (f'{self.label} [{entity.name}]', reverse('project_overview', args=[entity.pk])),
            ('Update', None),
        ]
