from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views import View

from pipes.access.models import AccessGroup, AccessRole, GroupMembership


class AccessGroupCreateView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        return render(request, 'access-group-create.html', {'right_sidebar_expanded': True})

    def post(self, request, *args, **kwargs):
        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        if not name:
            return render(request, 'access-group-create.html', {
                'right_sidebar_expanded': True,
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
        section = request.POST.get('section', '')
        url = reverse('access_group_detail', args=[group.pk])
        if section:
            url += f'?section={section}'
        return redirect(url)
