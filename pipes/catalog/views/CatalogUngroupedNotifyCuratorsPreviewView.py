from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogUngroupedScope
from pipes.catalog.views.CatalogGroupNotifyCuratorsPreviewView import reminder_preview


class CatalogUngroupedNotifyCuratorsPreviewView(LoginRequiredMixin, View):
    """Admin-only preview of the Ungrouped Items "Send curation reminder email" action on the
    catalog Manage page (ADR 0024 §6, ADR 0044). A CatalogUngroupedScope row is not required to
    exist: with none persisted there are simply no bound curators yet."""

    def post(self, request, pk, *args, **kwargs):
        catalog = get_object_or_404(Catalog, pk=pk)
        user = request.user
        is_admin = user.is_superuser or user_has_role_on_object(user, catalog, min_level=5)
        if not is_admin:
            raise PermissionDenied
        scope = CatalogUngroupedScope.objects.filter(catalog=catalog).first() or CatalogUngroupedScope(catalog=catalog)
        return reminder_preview(request, catalog, scope, 'Ungrouped Items')
