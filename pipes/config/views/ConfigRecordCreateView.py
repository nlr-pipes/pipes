from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import IntegrityError
from django.shortcuts import render, redirect
from django.urls import reverse
from django.views import View

from pipes.config.models import ConfigRecord
from pipes.config.views.ConfigRecordListView import _section_from_request


VALID_FORMATS = ('TOML', 'JSON', 'YAML')


class ConfigRecordCreateView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        section = _section_from_request(request)
        return render(request, 'config-record-create.html', {
            'section': section,
            'fmt': 'TOML',
        })

    def post(self, request, *args, **kwargs):
        section = _section_from_request(request)
        name = request.POST.get('name', '').strip()
        fmt = request.POST.get('format', 'TOML').strip().upper()
        content = request.POST.get('content', '').strip()

        uploaded_file = request.FILES.get('config_file')
        if uploaded_file:
            content = uploaded_file.read().decode('utf-8', errors='replace').strip()
            ext = uploaded_file.name.rsplit('.', 1)[-1].upper()
            if not fmt or fmt not in VALID_FORMATS:
                fmt = {'YML': 'YAML'}.get(ext, ext) if ext in ('TOML', 'JSON', 'YAML', 'YML') else fmt
            if not name:
                name = uploaded_file.name.rsplit('.', 1)[0]

        ctx = {'section': section, 'name': name, 'fmt': fmt, 'content': content}

        if not name:
            ctx['errors'] = ['Name is required.']
            return render(request, 'config-record-create.html', ctx)

        if fmt not in VALID_FORMATS:
            ctx['errors'] = [f"Format must be one of: {', '.join(VALID_FORMATS)}."]
            return render(request, 'config-record-create.html', ctx)

        family = request.session.get('active_family', 'default')
        try:
            record = ConfigRecord.objects.create(
                name=name,
                data=content,
                format=fmt,
                family=family,
                status=ConfigRecord.Status.DRAFT,
                is_catalog=(section == 'catalog'),
                created_by=request.user,
                updated_by=request.user,
            )
        except IntegrityError:
            ctx['errors'] = [f'A config record named "{name}" already exists. Please choose a different name.']
            return render(request, 'config-record-create.html', ctx)

        update_url_name = 'catalog_config_record_update' if section == 'catalog' else 'myspace_config_record_update'
        return redirect(reverse(update_url_name, kwargs={'pk': record.pk}))
