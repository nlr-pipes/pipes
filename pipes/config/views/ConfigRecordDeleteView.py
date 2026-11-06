from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.config.models import ConfigRecord
from pipes.config.views.ConfigRecordListView import _section_from_request


def _update_url(section, pk):
    url_name = {
        'mycatalog_model': 'mycatalog_model_config_record_update',
        'mycatalog_dataset': 'mycatalog_dataset_config_record_update',
    }.get(section, 'myproject_config_record_update')
    return reverse(url_name, kwargs={'pk': pk})


def _list_url(section):
    url_name = {
        'mycatalog_model': 'mycatalog_model_list',
        'mycatalog_dataset': 'mycatalog_dataset_list',
    }.get(section, 'myproject_config_record_list')
    return reverse(url_name)


class ConfigRecordDeleteView(LoginRequiredMixin, View):

    def post(self, request, pk, *args, **kwargs):
        section = _section_from_request(request)
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, record, min_level=5):
            return HttpResponseForbidden('Admin role required to delete this record.')
        if record.status == ConfigRecord.Status.SUBMITTED and not record.note:
            messages.error(request, f'Config record "{record.name}" cannot be deleted because it has been submitted.')
            return redirect(_update_url(section, pk))
        name = record.name
        record.delete()
        messages.success(request, f'Config record "{name}" was deleted.')
        return redirect(_list_url(section))
