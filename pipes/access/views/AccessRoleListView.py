from django.views.generic import TemplateView

from pipes.domain.mixins import EntityContextMixin


class AccessRoleListView(EntityContextMixin, TemplateView):
    template_name = "access-role-list.html"
