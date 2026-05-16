from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, AccessRole, GroupMembership


class AccessGroupDetailView(LoginRequiredMixin, View):

    def _get_group_or_403(self, request, pk):
        group = get_object_or_404(AccessGroup, pk=pk)
        if group.created_by != request.user:
            return None, HttpResponseForbidden('You do not have permission to manage this group.')
        return group, None

    def _base_ctx(self, group):
        members = group.memberships.select_related('user', 'role').order_by('user__email')
        roles = AccessRole.objects.all().order_by('level')
        return {
            'right_sidebar_expanded': True,
            'group': group,
            'members': members,
            'roles': roles,
        }

    def get(self, request, pk, *args, **kwargs):
        group, error = self._get_group_or_403(request, pk)
        if error:
            return error
        return render(request, 'access-group-detail.html', self._base_ctx(group))

    def post_add_member(self, request, pk):
        group, error = self._get_group_or_403(request, pk)
        if error:
            return error
        user_id = request.POST.get('user_id')
        role_id = request.POST.get('role_id')
        add_error = None
        if user_id and role_id:
            try:
                user = User.objects.get(pk=user_id)
                role = AccessRole.objects.get(pk=role_id)
                _, created = GroupMembership.objects.get_or_create(
                    user=user, group=group, defaults={'role': role}
                )
                if not created:
                    add_error = f'{user.email} is already a member of this group.'
            except (User.DoesNotExist, AccessRole.DoesNotExist):
                add_error = 'Invalid user or role.'
        else:
            add_error = 'A role must be selected.'
        ctx = self._base_ctx(group)
        if add_error:
            ctx['error'] = add_error
        if request.headers.get('HX-Request'):
            return render(request, 'access-group-members-partial.html', ctx)
        return render(request, 'access-group-detail.html', ctx)

    def post_remove_member(self, request, pk, uid):
        group, error = self._get_group_or_403(request, pk)
        if error:
            return error
        GroupMembership.objects.filter(user_id=uid, group=group).delete()
        ctx = self._base_ctx(group)
        if request.headers.get('HX-Request'):
            return render(request, 'access-group-members-partial.html', ctx)
        return render(request, 'access-group-detail.html', ctx)
