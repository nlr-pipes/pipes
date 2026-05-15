from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.configloader.models import ConfigRecord


class ConfigRecordDeleteView(View):

    def post(self, request, pk, *args, **kwargs):
        record = get_object_or_404(ConfigRecord, pk=pk)

        if record.status == ConfigRecord.Status.SUBMITTED:
            messages.error(request, f'Config record "{record.name}" cannot be deleted because it has been submitted.')
            return redirect(f"{reverse('config_record_create')}?id={pk}")

        name = record.name
        record.delete()
        messages.success(request, f'Config record "{name}" was deleted.')
        return redirect(reverse('config_record_list'))
