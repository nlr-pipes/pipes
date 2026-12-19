"""Email 3: a catalog admin added masters to a catalog; one digest per item contact (ADR 0043)."""
from collections.abc import Sequence

from django.core.mail import send_mail
from django.template.loader import render_to_string

from pipes.notification.helpers.intake.submitted import KIND_LABELS, submitter_display_name
from pipes.notification.helpers.shared.addresses import unique_addresses
from pipes.notification.helpers.shared.item_contacts import item_contacts
from pipes.notification.helpers.shared.items import item_detail_url, item_display_name
from pipes.notification.helpers.shared.sender import fail_safe


@fail_safe(lambda subject, body, address: f'added-by-admin email (to={address})')
def _send_one(subject, body, address) -> bool:
    send_mail(subject, body, None, [address])
    return True


@fail_safe(lambda request, catalog, items: f'added-by-admin emails (catalog={catalog.pk})')
def send_added_by_admin_emails(request, catalog, items: Sequence) -> int:
    """Send each contact one message listing the added items they are a contact for.

    The acting admin is never emailed. Messages go out ordered by address.
    Returns how many were sent (0 on any failure); never raises.
    """
    own = (request.user.email or '').strip().lower()
    per_address: dict[str, list] = {}
    for item in items:
        entry = {
            'name': item_display_name(item),
            'kind_label': KIND_LABELS.get(item.entity.kind, item.entity.kind),
            'group_name': item.group.name if item.group else None,
            'url': item_detail_url(request, item),
        }
        for address in unique_addresses(item_contacts(item.pending_metadata), exclude=[own]):
            per_address.setdefault(address.lower(), []).append(entry)
    sent = 0
    for address in sorted(per_address):
        entries = per_address[address]
        context = {'catalog': catalog, 'items': entries, 'admin_name': submitter_display_name(request.user)}
        subject = render_to_string('notification/intake/added-by-admin-subject.txt', context).strip()
        body = render_to_string('notification/intake/added-by-admin-body.txt', context)
        if _send_one(subject, body, address):
            sent += 1
    return sent
