from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogUngroupedScope
from pipes.notification.helpers.recipients import resolve_curator_notifications, section_qualifying_count


class CatalogUngroupedNotifyCuratorsPreviewView(LoginRequiredMixin, View):
    """Admin-only preview of the Ungrouped Items "Send curation
    reminder email" action on the catalog Manage page (ADR 0024 §6) — returns
    recipient/item counts for the ungrouped scope only, without sending
    anything. Resolved the same way as the ungrouped scope's qualifying
    items elsewhere — a CatalogUngroupedScope row is not required to exist
    for the preview to work; with none persisted, there are simply no bound
    curators yet."""

    def post(self, request, pk, *args, **kwargs):
        catalog = get_object_or_404(Catalog, pk=pk)
        user = request.user
        is_admin = user.is_superuser or user_has_role_on_object(user, catalog, min_level=5)
        if not is_admin:
            raise PermissionDenied

        scope = CatalogUngroupedScope.objects.filter(catalog=catalog).first() or CatalogUngroupedScope(catalog=catalog)
        notifications = resolve_curator_notifications(
            catalog, scope=scope,
        ) if scope.pk else []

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
            'section_items': section_qualifying_count(catalog, scope),
        })
