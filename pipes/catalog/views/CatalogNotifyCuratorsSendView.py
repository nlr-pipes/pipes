from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog
from pipes.catalog.helpers.notify import resolve_curator_notifications, send_notification_email


class CatalogNotifyCuratorsSendView(LoginRequiredMixin, View):
    """Admin-only "Notify Curators via Email" action on the catalog curation
    page — sends each curator a personalized email listing their outstanding
    curation items, then redirects back to the curation page with a
    success/warning banner summarizing how many were actually sent."""

    def post(self, request, pk, *args, **kwargs):
        catalog = get_object_or_404(Catalog, pk=pk)
        user = request.user
        is_admin = user.is_superuser or user_has_role_on_object(user, catalog, min_level=5)
        if not is_admin:
            raise PermissionDenied

        require_public_approval = request.POST.get('require_public_approval') == '1'
        notifications = resolve_curator_notifications(catalog, require_public_approval)

        sent = 0
        for notification in notifications:
            if send_notification_email(request, catalog, notification, require_public_approval):
                sent += 1

        total = len(notifications)
        if total == 0:
            messages.info(request, "No curators had pending items to be notified about.")
        elif sent == total:
            messages.success(request, f"Emails sent to {sent} curator{'' if sent == 1 else 's'}.")
        else:
            messages.warning(
                request,
                f"Emails sent to {sent} of {total} curator{'' if total == 1 else 's'}.",
            )

        return redirect('catalog_curation', pk=catalog.pk)
