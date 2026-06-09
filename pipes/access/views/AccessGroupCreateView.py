from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import redirect, render
from django.views import View

from pipes.access.models import AccessGroup, AccessRole, GroupMembership
from pipes.access.views.AccessGroupListView import (
    _section_from_request, _group_detail_url, _group_list_url, _group_create_url,
)


class AccessGroupCreateView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        section = _section_from_request(request)
        return render(request, 'access-group-create.html', {
            'right_sidebar_expanded': True,
            'section': section,
            'group_list_url': _group_list_url(section),
        })

    def post(self, request, *args, **kwargs):
        section = _section_from_request(request)
        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        if not name:
            return render(request, 'access-group-create.html', {
                'right_sidebar_expanded': True,
                'section': section,
                'group_list_url': _group_list_url(section),
                'errors': ['Name is required.'],
                'name': name,
                'description': description,
            })
        group = AccessGroup.objects.create(
            name=name,
            description=description or None,
        )
        admin_role = AccessRole.objects.get(name='Admin')
        GroupMembership.objects.create(user=request.user, group=group, role=admin_role)
        return redirect(_group_detail_url(section, group.pk))
