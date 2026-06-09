from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from pipes.access.models import AccessGroup, GroupResourceBinding
from pipes.access.utils import user_level_in_group
from pipes.access.views.AccessGroupListView import (
    _section_from_request, _group_list_url, _group_detail_url, _group_delete_url,
)


class AccessGroupDeleteView(LoginRequiredMixin, View):

    def post(self, request, pk, *args, **kwargs):
        section = _section_from_request(request)
        group = get_object_or_404(AccessGroup, pk=pk)
        if user_level_in_group(request.user, group) < 4:
            return HttpResponseForbidden('You do not have permission to delete this group.')
        binding_count = GroupResourceBinding.objects.filter(group=group).count()
        if binding_count > 0:
            return render(request, 'access-group-confirm-delete.html', {
                'right_sidebar_expanded': True,
                'section': section,
                'group': group,
                'binding_count': binding_count,
                'error': f'This group is bound to {binding_count} record(s). Remove all bindings first.',
                'group_list_url': _group_list_url(section),
                'group_detail_url': _group_detail_url(section, group.pk),
            })
        group.delete()
        return redirect(_group_list_url(section))
