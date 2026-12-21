"""Email 1: a master was submitted to a catalog; tell the submitter, Cc the item's contacts (ADR 0043)."""
from django.core.mail import EmailMessage
from django.template.loader import render_to_string

from pipes.notification.helpers.addresses import unique_addresses
from pipes.notification.helpers.item_contacts import item_contacts
from pipes.notification.helpers.items import item_detail_url, item_display_name
from pipes.notification.helpers.sender import fail_safe

KIND_LABELS = {'catalog_model': 'Model', 'catalog_dataset': 'Dataset'}


def submitter_display_name(user) -> str:
    return user.get_full_name() or user.email or user.get_username()


@fail_safe(lambda subject, body, to, cc: f'submission email (to={to}, cc={cc})')
def _send(subject, body, to, cc) -> bool:
    EmailMessage(subject, body, None, to, cc=cc).send()
    return True


@fail_safe(lambda request, item: f'submission email (item={item.pk})')
def send_submitted_emails(request, item) -> int:
    """Send ONE message: To the submitter, Cc the item's contacts.

    When the submitter has no email address the contacts are the To line instead.
    Returns the number of messages sent (0 or 1); never raises.
    """
    submitter = unique_addresses([request.user.email or ''])
    contacts = unique_addresses(item_contacts(item.pending_metadata), exclude=submitter)
    to, cc = (submitter, contacts) if submitter else (contacts, [])
    if not to:
        return 0
    context = {
        'item_name': item_display_name(item),
        'catalog': item.catalog,
        'group_name': item.group.name if item.group else None,
        'kind_label': KIND_LABELS.get(item.entity.kind, item.entity.kind),
        'pre_approved_public': item.pre_approved_public,
        'submitter_name': submitter_display_name(request.user),
        'item_url': item_detail_url(request, item),
        'cc_addresses': cc,
    }
    subject = ' '.join(render_to_string('notification/intake/submitted-subject.txt', context).split())
    body = render_to_string('notification/intake/submitted-body.txt', context)
    return 1 if _send(subject, body, to, cc) else 0
