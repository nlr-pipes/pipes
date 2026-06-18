from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.config.models import ConfigRecord
from pipes.config.views.ConfigRecordListView import _section_from_request


class ConfigRecordUpdateView(LoginRequiredMixin, View):

    def get(self, request, pk, *args, **kwargs):
        record = get_object_or_404(ConfigRecord, pk=pk)
        section = _section_from_request(request)
        ctx = {
            'record': record,
            'section': section,
            'name': record.name,
            'fmt': record.format,
            'content': record.data or '',
            'right_sidebar_expanded': True,
        }
        return render(request, 'config-record-update.html', ctx)

    def post(self, request, pk, *args, **kwargs):
        # Implemented in Task 3
        from django.http import HttpResponse
        return HttpResponse(status=405)
