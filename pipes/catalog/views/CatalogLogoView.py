from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.views import View

from pipes.catalog.helpers.logo import (
    MAX_LOGO_BYTES, LogoError, delete_stored, prepare_logo, validate_logo_bytes,
)
from pipes.catalog.helpers.visibility import is_catalog_admin
from pipes.catalog.models import Catalog, CatalogGroup


class CatalogLogoView(LoginRequiredMixin, View):
    """Catalog Admin sets, replaces or removes the logo of the catalog or of one
    of its groups (ADR 0040 §3). `target` is `catalog` or `group:<pk>`.
    Precedence: `remove`, then an uploaded `logo_file`, then `logo_url`. The
    image is downloaded and validated before anything is written; a refused
    logo leaves the current one in place."""

    http_method_names = ['post', 'options']

    def post(self, request, pk, *args, **kwargs):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not is_catalog_admin(request.user, catalog):
            raise PermissionDenied
        target = self._target(request.POST.get('target', ''), catalog)
        label = 'catalog' if target is catalog else f'group {target.name}'

        try:
            if request.POST.get('remove') == '1':
                new_file, message = None, f'Removed the logo of the {label}.'
            else:
                new_file = self._new_file(request)
                message = f'Saved the logo of the {label}.'
        except LogoError as exc:
            messages.error(request, exc.message)
            return redirect('catalog_detail', pk=catalog.pk)

        with transaction.atomic():
            old_name = target.logo.name if target.logo else ''
            if new_file is None:
                target.logo = None
            else:
                target.logo.save(new_file.name, new_file, save=False)
            fields = ['logo']
            if target is catalog:
                target.updated_by = request.user
                fields += ['updated_by', 'updated_at']
            target.save(update_fields=fields)
            delete_stored(old_name)
        messages.success(request, message)
        return redirect('catalog_detail', pk=catalog.pk)

    @staticmethod
    def _target(value, catalog):
        if value == 'catalog':
            return catalog
        kind, _, raw = value.partition(':')
        if kind == 'group' and raw.isdecimal():
            return get_object_or_404(CatalogGroup, pk=int(raw), catalog=catalog)
        raise Http404

    @staticmethod
    def _new_file(request):
        upload = request.FILES.get('logo_file')
        if upload is not None:
            if upload.size > MAX_LOGO_BYTES:
                raise LogoError('The logo file is larger than 2 MB.')
            return validate_logo_bytes(upload.read())
        url = request.POST.get('logo_url', '').strip()
        if not url:
            raise LogoError('Choose an image file or enter a logo URL.')
        result = prepare_logo(url)
        if result.error:
            raise LogoError(result.error)
        return result.file
