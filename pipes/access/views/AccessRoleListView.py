from django.views.generic import TemplateView

from pipes.domain.views.EntityContextMixin import EntityContextMixin


class AccessRoleListView(EntityContextMixin, TemplateView):
    template_name = "access-role-list.html"
