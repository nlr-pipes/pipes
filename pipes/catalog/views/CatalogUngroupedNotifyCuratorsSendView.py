from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog, CatalogUngroupedScope
from pipes.notification.helpers.curation.reminder import send_notification_email
from pipes.notification.helpers.curation.recipients import resolve_curator_notifications


class CatalogUngroupedNotifyCuratorsSendView(LoginRequiredMixin, View):
    """Admin-only Ungrouped Items "Send curation reminder email" action
    on the catalog Manage page (ADR 0024 §6) — emails only the catalog's
    ungrouped-scope curators about ungrouped outstanding items, then
    redirects back to the Manage page with a success/warning banner."""

    def post(self, request, pk, *args, **kwargs):
        catalog = get_object_or_404(Catalog, pk=pk)
        user = request.user
        is_admin = user.is_superuser or user_has_role_on_object(user, catalog, min_level=5)
        if not is_admin:
            raise PermissionDenied

        scope = CatalogUngroupedScope.objects.filter(catalog=catalog).first()
        notifications = resolve_curator_notifications(
            catalog, scope=scope,
        ) if scope is not None else []

        sent = 0
        for notification in notifications:
            if send_notification_email(request, catalog, notification):
                sent += 1

        total = len(notifications)
        if total == 0:
            messages.info(request, 'No curators in "Ungrouped Items" had pending items to be notified about.')
        elif sent == total:
            messages.success(request, f"Emails sent to {sent} curator{'' if sent == 1 else 's'} in \"Ungrouped Items\".")
        else:
            messages.warning(
                request,
                f"Emails sent to {sent} of {total} curator{'' if total == 1 else 's'} in \"Ungrouped Items\".",
            )

        return redirect('catalog_detail', pk=catalog.pk)
