from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, AccessRole, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.configloader.models import ConfigRecord


def _render_collaborators_partial(request, record, error=None):
    ct = ContentType.objects.get_for_model(ConfigRecord)
    group_bindings = GroupResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk
    ).select_related('group', 'role')
    user_bindings = UserResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk
    ).select_related('user', 'role')
    roles = AccessRole.objects.all().order_by('level')
    user_groups = AccessGroup.objects.filter(created_by=request.user)
    is_admin = user_has_role_on_object(request.user, record, min_level=4)
    return render(request, 'partials/config-record-collaborators.html', {
        'record': record,
        'group_bindings': group_bindings,
        'user_bindings': user_bindings,
        'roles': roles,
        'user_groups': user_groups,
        'is_admin': is_admin,
        'creator': record.created_by,
        'error': error,
    })


class ConfigRecordAccessGroupAddView(LoginRequiredMixin, View):

    def post(self, request, pk):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not user_has_role_on_object(request.user, record, min_level=4):
            return HttpResponseForbidden()

        group_id = request.POST.get('group_id')
        role_id = request.POST.get('role_id')
        group = get_object_or_404(AccessGroup, pk=group_id, created_by=request.user)
        role = get_object_or_404(AccessRole, pk=role_id)

        ct = ContentType.objects.get_for_model(ConfigRecord)
        _binding, created = GroupResourceBinding.objects.get_or_create(
            group=group,
            content_type=ct,
            object_id=record.pk,
            defaults={'role': role},
        )
        if not created:
            error = f'"{group.name}" already has access to this record.'
            return _render_collaborators_partial(request, record, error=error)

        return _render_collaborators_partial(request, record)
