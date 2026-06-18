from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import IntegrityError
from django.shortcuts import render, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.config.models import ConfigRecord
from pipes.config.views.ConfigRecordListView import _section_from_request
from pipes.domain.models import Entity
from pipes.family.models import FamilyKind


VALID_FORMATS = ('TOML', 'JSON', 'YAML')


def _resolve_intake_context(request):
    """
    Read anchor/kind GET params and return (anchor_entity, intake_kind) or (None, None)
    if params are absent, invalid, or the user lacks access to the anchor entity.
    """
    try:
        anchor_pk = int(request.GET.get('anchor', ''))
        kind = request.GET.get('kind', '').strip()
    except (ValueError, TypeError):
        return None, None

    if not kind:
        return None, None

    active_family = request.session.get('active_family', 'default')
    if not FamilyKind.objects.filter(family=active_family, kind=kind).exists():
        return None, None

    try:
        anchor_entity = Entity.objects.get(pk=anchor_pk)
    except Entity.DoesNotExist:
        return None, None

    if not request.user.is_superuser and not user_has_role_on_object(request.user, anchor_entity, min_level=1):
        return None, None

    return anchor_entity, kind


class ConfigRecordCreateView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        section = _section_from_request(request)
        anchor_entity, intake_kind = _resolve_intake_context(request)
        ctx = {
            'section': section,
            'fmt': 'TOML',
            'anchor_entity': anchor_entity,
            'intake_kind': intake_kind,
        }
        return render(request, 'config-record-create.html', ctx)

    def post(self, request, *args, **kwargs):
        section = _section_from_request(request)
        name = request.POST.get('name', '').strip()
        fmt = request.POST.get('format', 'TOML').strip().upper()
        content = request.POST.get('content', '').strip()
        anchor_pk = request.POST.get('anchor_pk', '').strip()
        intake_kind = request.POST.get('intake_kind', '').strip()

        uploaded_file = request.FILES.get('config_file')
        if uploaded_file:
            content = uploaded_file.read().decode('utf-8', errors='replace').strip()
            ext = uploaded_file.name.rsplit('.', 1)[-1].upper()
            if not fmt or fmt not in VALID_FORMATS:
                fmt = {'YML': 'YAML'}.get(ext, ext) if ext in ('TOML', 'JSON', 'YAML', 'YML') else fmt
            if not name:
                name = uploaded_file.name.rsplit('.', 1)[0]

        # Re-resolve anchor context from POST hidden fields
        anchor_entity = None
        if anchor_pk and intake_kind:
            try:
                anchor_entity = Entity.objects.get(pk=int(anchor_pk))
                active_family = request.session.get('active_family', 'default')
                if not FamilyKind.objects.filter(family=active_family, kind=intake_kind).exists():
                    anchor_entity = None
                    intake_kind = ''
                elif not request.user.is_superuser and not user_has_role_on_object(request.user, anchor_entity, min_level=1):
                    anchor_entity = None
                    intake_kind = ''
            except (ValueError, Entity.DoesNotExist):
                anchor_entity = None
                intake_kind = ''

        ctx = {
            'section': section,
            'name': name,
            'fmt': fmt,
            'content': content,
            'anchor_entity': anchor_entity,
            'intake_kind': intake_kind,
        }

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
                anchor=anchor_entity,
                created_by=request.user,
                updated_by=request.user,
            )
        except IntegrityError:
            ctx['errors'] = [f'A config record named "{name}" already exists. Please choose a different name.']
            return render(request, 'config-record-create.html', ctx)

        update_url_name = 'catalog_config_record_update' if section == 'catalog' else 'myspace_config_record_update'
        update_url = reverse(update_url_name, kwargs={'pk': record.pk})
        if intake_kind:
            update_url += f'?kind={intake_kind}'
        return redirect(update_url)
