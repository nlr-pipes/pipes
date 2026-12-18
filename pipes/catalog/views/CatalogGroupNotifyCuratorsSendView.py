from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import CatalogGroup
from pipes.notification.helpers.curation.reminder import send_notification_email
from pipes.notification.helpers.curation.recipients import resolve_curator_notifications


class CatalogGroupNotifyCuratorsSendView(LoginRequiredMixin, View):
    """Admin-only per-CatalogGroup "Send curation reminder email" action
    on the catalog Manage page (ADR 0024 §6) — emails only this group's own
    curators about this group's own outstanding items, then redirects back
    to the Manage page with a success/warning banner."""

    def post(self, request, pk, cgid, *args, **kwargs):
        catalog_group = get_object_or_404(CatalogGroup.objects.select_related('catalog'), pk=cgid, catalog_id=pk)
        user = request.user
        is_admin = user.is_superuser or user_has_role_on_object(user, catalog_group.catalog, min_level=5)
        if not is_admin:
            raise PermissionDenied

        catalog = catalog_group.catalog
        notifications = resolve_curator_notifications(catalog, scope=catalog_group)

        sent = 0
        for notification in notifications:
            if send_notification_email(request, catalog, notification):
                sent += 1

        total = len(notifications)
        if total == 0:
            messages.info(request, f'No curators in "{catalog_group.name}" had pending items to be notified about.')
        elif sent == total:
            messages.success(request, f"Emails sent to {sent} curator{'' if sent == 1 else 's'} in \"{catalog_group.name}\".")
        else:
            messages.warning(
                request,
                f"Emails sent to {sent} of {total} curator{'' if total == 1 else 's'} in \"{catalog_group.name}\".",
            )

        return redirect('catalog_detail', pk=catalog.pk)
