from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView

from pipes.access.models import AccessGroup


class AccessGroupListView(LoginRequiredMixin, ListView):
    model = AccessGroup
    template_name = 'access-group-list.html'
    context_object_name = 'access_groups'

    def get_queryset(self):
        return AccessGroup.objects.filter(created_by=self.request.user).prefetch_related('users')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['right_sidebar_expanded'] = True
        return ctx
