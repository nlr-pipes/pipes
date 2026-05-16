from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, AccessRole, GroupMembership


class AccessGroupMemberRoleUpdateView(LoginRequiredMixin, View):

    def post(self, request, pk, uid):
        group = get_object_or_404(AccessGroup, pk=pk)
        if group.created_by != request.user:
            return HttpResponseForbidden()
        role_id = request.POST.get('role_id')
        role = get_object_or_404(AccessRole, pk=role_id)
        GroupMembership.objects.filter(user_id=uid, group=group).update(role=role)
        members = group.memberships.select_related('user', 'role').order_by('user__email')
        roles = AccessRole.objects.all().order_by('level')
        ctx = {'group': group, 'members': members, 'roles': roles}
        if request.headers.get('HX-Request'):
            return render(request, 'access-group-members-partial.html', ctx)
        return render(request, 'access-group-detail.html', {**ctx, 'right_sidebar_expanded': True})
