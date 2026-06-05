from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from pipes.access.models import AccessGroup, GroupResourceBinding
from pipes.access.utils import user_level_in_group


class AccessGroupDeleteView(LoginRequiredMixin, View):

    def post(self, request, pk, *args, **kwargs):
        group = get_object_or_404(AccessGroup, pk=pk)
        if user_level_in_group(request.user, group) < 4:
            return HttpResponseForbidden('You do not have permission to delete this group.')
        binding_count = GroupResourceBinding.objects.filter(group=group).count()
        if binding_count > 0:
            return render(request, 'access-group-confirm-delete.html', {
                'right_sidebar_expanded': True,
                'group': group,
                'binding_count': binding_count,
                'error': f'This group is bound to {binding_count} record(s). Remove all bindings first.',
            })
        group.delete()
        section = request.GET.get('section', '')
        url = reverse('access_group_list')
        if section:
            url += f'?section={section}'
        return redirect(url)
