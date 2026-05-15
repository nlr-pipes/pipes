from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup


class AccessGroupDetailView(LoginRequiredMixin, View):

    def _get_group_or_403(self, request, pk):
        group = get_object_or_404(AccessGroup, pk=pk)
        if group.created_by != request.user:
            return None, HttpResponseForbidden('You do not have permission to manage this group.')
        return group, None

    def get(self, request, pk, *args, **kwargs):
        group, error = self._get_group_or_403(request, pk)
        if error:
            return error
        return render(request, 'access-group-detail.html', {
            'group': group,
            'members': group.users.all().order_by('username'),
        })

    def post_add_member(self, request, pk):
        group, error = self._get_group_or_403(request, pk)
        if error:
            return error
        user_id = request.POST.get('user_id')
        add_error = None
        if user_id:
            from django.contrib.auth.models import User
            try:
                user = User.objects.get(pk=user_id)
                group.users.add(user)
            except User.DoesNotExist:
                add_error = 'User not found.'
        ctx = {
            'group': group,
            'members': group.users.all().order_by('username'),
        }
        if add_error:
            ctx['error'] = add_error
        if request.headers.get('HX-Request'):
            return render(request, 'access-group-members-partial.html', ctx)
        return render(request, 'access-group-detail.html', ctx)

    def post_remove_member(self, request, pk, uid):
        group, error = self._get_group_or_403(request, pk)
        if error:
            return error
        from django.contrib.auth.models import User
        try:
            user = User.objects.get(pk=uid)
            group.users.remove(user)
        except User.DoesNotExist:
            pass
        if request.headers.get('HX-Request'):
            return render(request, 'access-group-members-partial.html', {
                'group': group,
                'members': group.users.all().order_by('username'),
            })
        return render(request, 'access-group-detail.html', {
            'group': group,
            'members': group.users.all().order_by('username'),
        })
