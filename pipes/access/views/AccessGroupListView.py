from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView

from pipes.access.models import AccessGroup


class AccessGroupListView(LoginRequiredMixin, ListView):
    model = AccessGroup
    template_name = 'access-group-list.html'
    context_object_name = 'access_groups'

    def get_queryset(self):
        user = self.request.user
        return AccessGroup.objects.filter(
            memberships__user=user
        ).distinct().order_by('name')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['right_sidebar_expanded'] = True
        user = self.request.user
        ctx['manageable_group_ids'] = set(
            AccessGroup.objects.filter(
                memberships__user=user,
                memberships__role__level__gte=4,
            ).values_list('pk', flat=True)
        )
        return ctx
