from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import CatalogGroup
from pipes.notification.helpers.recipients import resolve_curator_notifications, section_qualifying_count


class CatalogGroupNotifyCuratorsPreviewView(LoginRequiredMixin, View):
    """Admin-only preview of the per-CatalogGroup "Send curation
    reminder email" action on the catalog Manage page (ADR 0024 §6) — returns
    this group's recipient emails and distinct pending-item count, without
    sending anything, so the confirmation modal can show a summary first."""

    def post(self, request, pk, cgid, *args, **kwargs):
        catalog_group = get_object_or_404(CatalogGroup.objects.select_related('catalog'), pk=cgid, catalog_id=pk)
        user = request.user
        is_admin = user.is_superuser or user_has_role_on_object(user, catalog_group.catalog, min_level=5)
        if not is_admin:
            raise PermissionDenied

        notifications = resolve_curator_notifications(
            catalog_group.catalog, scope=catalog_group,
        )

        distinct_item_ids = {
            notify_item.item.pk
            for notification in notifications
            for notify_item in notification.items
        }

        return JsonResponse({
            'recipients': len(notifications),
            # Blind-copied on every reminder (notification/helpers/curation.py:send_notification_email).
            'bcc_email': settings.PIPES_TEAM_EMAIL or '',
            'recipient_emails': [n.user.email for n in notifications],
            'items': len(distinct_item_ids),
            'section_items': section_qualifying_count(catalog_group.catalog, catalog_group),
        })
