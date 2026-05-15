from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.configloader.models import ConfigRecord


class ConfigRecordDeleteView(LoginRequiredMixin, View):

    def post(self, request, pk, *args, **kwargs):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not user_has_role_on_object(request.user, record, min_level=4):
            return HttpResponseForbidden('Admin role required to delete this record.')
        if record.status == ConfigRecord.Status.SUBMITTED:
            messages.error(request, f'Config record "{record.name}" cannot be deleted because it has been submitted.')
            return redirect(f"{reverse('config_record_create')}?id={pk}")
        name = record.name
        record.delete()
        messages.success(request, f'Config record "{name}" was deleted.')
        return redirect(reverse('config_record_list'))
