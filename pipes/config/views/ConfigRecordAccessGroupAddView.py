from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding
from pipes.access.utils import mirror_group_binding_add, render_collaborators_partial, user_has_role_on_object
from pipes.config.models import ConfigRecord

_ADD_URL = 'config_record_access_group_add'
_REVOKE_URL = 'config_record_access_group_revoke'

CATALOG_CONTEXT_KINDS = ('catalog_model', 'catalog_dataset')


class ConfigRecordAccessGroupAddView(LoginRequiredMixin, View):

    def post(self, request, pk):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, record, min_level=4):
            return HttpResponseForbidden()

        group_id = request.POST.get('group_id', '').strip()
        if not group_id:
            return render_collaborators_partial(request, record, _ADD_URL, _REVOKE_URL, error='Please select a group.')
        group = get_object_or_404(AccessGroup, pk=group_id)
        if not request.user.is_superuser and not GroupMembership.objects.filter(user=request.user, group=group, role__level__gte=4).exists():
            return HttpResponseForbidden()

        ct = ContentType.objects.get_for_model(ConfigRecord)
        _, created = GroupResourceBinding.objects.get_or_create(
            group=group,
            content_type=ct,
            object_id=record.pk,
        )
        if not created:
            error = f'"{group.name}" already has access to this record.'
            return render_collaborators_partial(request, record, _ADD_URL, _REVOKE_URL, error=error)

        if record.context_kind in CATALOG_CONTEXT_KINDS:
            mirror_group_binding_add(group, record.entities.all())

        return render_collaborators_partial(request, record, _ADD_URL, _REVOKE_URL)
