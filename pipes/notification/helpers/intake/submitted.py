"""Email 1: a master was submitted to a catalog; tell the submitter and the item's contacts (ADR 0043)."""
from django.core.mail import send_mail
from django.template.loader import render_to_string

from pipes.notification.helpers.shared.addresses import unique_addresses
from pipes.notification.helpers.shared.item_contacts import item_contacts
from pipes.notification.helpers.shared.items import item_detail_url, item_display_name
from pipes.notification.helpers.shared.sender import fail_safe

KIND_LABELS = {'catalog_model': 'Model', 'catalog_dataset': 'Dataset'}


def submitter_display_name(user) -> str:
    return user.get_full_name() or user.email or user.get_username()


@fail_safe(lambda subject, body, address: f'submission email (to={address})')
def _send_one(subject, body, address) -> bool:
    send_mail(subject, body, None, [address])
    return True


@fail_safe(lambda request, item: f'submission emails (item={item.pk})')
def send_submitted_emails(request, item) -> int:
    """Send one message to the submitter and to each contact of the item.

    Returns how many were sent (0 on any failure); never raises.
    """
    recipients = unique_addresses(
        [request.user.email or ''], item_contacts(item.pending_metadata))
    if not recipients:
        return 0
    name = item_display_name(item)
    context = {
        'item_name': name,
        'catalog': item.catalog,
        'group_name': item.group.name if item.group else None,
        'kind_label': KIND_LABELS.get(item.entity.kind, item.entity.kind),
        'pre_approved_public': item.pre_approved_public,
        'submitter_name': submitter_display_name(request.user),
        'item_url': item_detail_url(request, item),
    }
    subject = render_to_string('notification/intake/submitted-subject.txt', context).strip()
    body = render_to_string('notification/intake/submitted-body.txt', context)
    return sum(1 for address in recipients if _send_one(subject, body, address))
