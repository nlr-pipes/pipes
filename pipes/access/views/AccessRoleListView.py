from django.views.generic import TemplateView

from pipes.domain.mixins import EntityContextMixin
from pipes.access.views.AccessGroupListView import _section_from_request


class AccessRoleListView(EntityContextMixin, TemplateView):
    template_name = "access-role-list.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['section'] = _section_from_request(self.request)
        return ctx
