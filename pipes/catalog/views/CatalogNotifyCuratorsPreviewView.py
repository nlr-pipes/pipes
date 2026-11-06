from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog
from pipes.catalog.helpers.notify import resolve_curator_notifications, section_count


class CatalogNotifyCuratorsPreviewView(LoginRequiredMixin, View):
    """Admin-only preview of the "Notify Curators via Email" action on the
    catalog curation page — returns recipient/item/group counts without
    sending anything, so the confirmation modal can show a summary first."""

    def post(self, request, pk, *args, **kwargs):
        catalog = get_object_or_404(Catalog, pk=pk)
        user = request.user
        is_admin = user.is_superuser or user_has_role_on_object(user, catalog, min_level=5)
        if not is_admin:
            raise PermissionDenied

        require_public_approval = request.POST.get('require_public_approval') == '1'
        notifications = resolve_curator_notifications(catalog, require_public_approval)

        distinct_item_ids = {
            notify_item.curation_item.item_id
            for notification in notifications
            for notify_item in notification.items
        }

        return JsonResponse({
            'recipients': len(notifications),
            'items': len(distinct_item_ids),
            'groups': section_count(notifications),
        })
