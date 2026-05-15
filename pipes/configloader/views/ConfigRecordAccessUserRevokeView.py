from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.configloader.models import ConfigRecord
from pipes.configloader.views.ConfigRecordAccessGroupAddView import _render_collaborators_partial
from pipes.configloader.views.ConfigRecordAccessGroupRevokeView import _last_admin_check


class ConfigRecordAccessUserRevokeView(LoginRequiredMixin, View):

    def post(self, request, pk, uid):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not user_has_role_on_object(request.user, record, min_level=4):
            return HttpResponseForbidden()

        target_user = get_object_or_404(User, pk=uid)

        if target_user == record.created_by:
            error = "The record creator's binding cannot be revoked."
            return _render_collaborators_partial(request, record, error=error)

        ct = ContentType.objects.get_for_model(ConfigRecord)
        binding = UserResourceBinding.objects.filter(
            user=target_user, content_type=ct, object_id=record.pk
        ).first()

        if binding is None:
            return _render_collaborators_partial(request, record)

        if not _last_admin_check(record, exclude_urb_pk=binding.pk):
            error = 'Cannot revoke: at least one Admin must remain on this record.'
            return _render_collaborators_partial(request, record, error=error)

        binding.delete()
        return _render_collaborators_partial(request, record)
