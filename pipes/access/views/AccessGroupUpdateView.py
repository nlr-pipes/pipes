from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from pipes.access.models import AccessGroup
from pipes.access.utils import user_level_in_group
from pipes.access.views.AccessGroupListView import (
    _section_from_request, _group_detail_url, _group_list_url,
)


class AccessGroupUpdateView(LoginRequiredMixin, View):
    """Edit an AccessGroup's name/description. Admin-only (level >= 5 within
    the group itself — same gate as adding/removing members), consistent
    with every other group-management action."""

    def get(self, request, pk, *args, **kwargs):
        section = _section_from_request(request)
        group = get_object_or_404(AccessGroup, pk=pk)
        if user_level_in_group(request.user, group) < 5:
            return HttpResponseForbidden('You do not have permission to edit this group.')
        return render(request, 'access-group-update.html', {
            'right_sidebar_expanded': True,
            'section': section,
            'group': group,
            'name': group.name,
            'description': group.description or '',
            'group_list_url': _group_list_url(section),
            'group_detail_url': _group_detail_url(section, group.pk),
        })

    def post(self, request, pk, *args, **kwargs):
        section = _section_from_request(request)
        group = get_object_or_404(AccessGroup, pk=pk)
        if user_level_in_group(request.user, group) < 5:
            return HttpResponseForbidden('You do not have permission to edit this group.')
        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        if not name:
            return render(request, 'access-group-update.html', {
                'right_sidebar_expanded': True,
                'section': section,
                'group': group,
                'errors': ['Name is required.'],
                'name': name,
                'description': description,
                'group_list_url': _group_list_url(section),
                'group_detail_url': _group_detail_url(section, group.pk),
            })
        group.name = name
        group.description = description or None
        group.save(update_fields=['name', 'description'])
        return redirect(_group_detail_url(section, group.pk))
