from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import CatalogGroup
from pipes.notification.helpers.curation.recipients import resolve_curator_notifications
from pipes.notification.helpers.curation.reminder import build_reminder_plans
from pipes.notification.helpers.plan import parse_selection, safe_build, send_plans


def send_reminders(request, catalog, notifications, section_name):
    """Send the plans for the ticked curators and flash who got the reminder (ADR 0044)."""
    plans = safe_build(build_reminder_plans, request, catalog, notifications) or []
    emailed = send_plans(plans, parse_selection(request.POST), request.user)
    if not notifications:
        messages.info(request, f'No curators in "{section_name}" had pending items to be notified about.')
    elif emailed:
        n = len(emailed)
        messages.success(
            request, f'Emails sent to {n} curator{"" if n == 1 else "s"} in "{section_name}": {", ".join(emailed)}.')
    else:
        messages.info(request, f'No email was sent for "{section_name}".')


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

        send_reminders(request, catalog, notifications, catalog_group.name)

        return redirect('catalog_detail', pk=catalog.pk)
