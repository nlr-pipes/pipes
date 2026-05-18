from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.configloader.models import ConfigRecord


def _render_collaborators_partial(request, record, error=None):
    from pipes.configloader.views.ConfigRecordCreateView import _collaborators_context
    ctx = _collaborators_context(request, record)
    ctx['record'] = record
    ctx['error'] = error
    return render(request, 'partials/config-record-collaborators.html', ctx)


class ConfigRecordAccessGroupAddView(LoginRequiredMixin, View):

    def post(self, request, pk):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not user_has_role_on_object(request.user, record, min_level=4):
            return HttpResponseForbidden()

        group_id = request.POST.get('group_id')
        group = get_object_or_404(AccessGroup, pk=group_id)
        if not GroupMembership.objects.filter(user=request.user, group=group, role__level__gte=4).exists():
            return HttpResponseForbidden()

        ct = ContentType.objects.get_for_model(ConfigRecord)
        _, created = GroupResourceBinding.objects.get_or_create(
            group=group,
            content_type=ct,
            object_id=record.pk,
        )
        if not created:
            error = f'"{group.name}" already has access to this record.'
            return _render_collaborators_partial(request, record, error=error)

        return _render_collaborators_partial(request, record)
