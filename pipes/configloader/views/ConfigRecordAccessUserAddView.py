from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.configloader.models import ConfigRecord
from pipes.configloader.views.ConfigRecordAccessGroupAddView import _render_collaborators_partial


class ConfigRecordAccessUserAddView(LoginRequiredMixin, View):

    def post(self, request, pk):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not user_has_role_on_object(request.user, record, min_level=4):
            return HttpResponseForbidden()

        user_id = request.POST.get('user_id')
        role_id = request.POST.get('role_id')
        target_user = get_object_or_404(User, pk=user_id)
        role = get_object_or_404(AccessRole, pk=role_id)

        ct = ContentType.objects.get_for_model(ConfigRecord)
        _binding, created = UserResourceBinding.objects.get_or_create(
            user=target_user,
            content_type=ct,
            object_id=record.pk,
            defaults={'role': role},
        )
        if not created:
            error = f'"{target_user.username}" already has access to this record.'
            return _render_collaborators_partial(request, record, error=error)

        return _render_collaborators_partial(request, record)
