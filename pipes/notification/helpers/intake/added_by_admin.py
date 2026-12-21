"""Email 3: a catalog admin added masters to a catalog; one digest per item contact (ADR 0043, ADR 0044)."""
from collections.abc import Sequence

from django.template.loader import render_to_string

from pipes.notification.helpers.addresses import unique_addresses
from pipes.notification.helpers.intake.submitted import KIND_LABELS, submitter_display_name
from pipes.notification.helpers.item_contacts import item_contacts
from pipes.notification.helpers.items import item_detail_url, item_display_name
from pipes.notification.helpers.plan import EmailPlan, RecipientGroup


def build_added_by_admin_plans(request, catalog, items: Sequence) -> list[EmailPlan]:
    """One plan per contact, listing the added items they are a contact for.

    The acting admin is never in To but is a fixed Cc on every plan (when they have an email
    address), so they have a copy of what was sent. Plans are ordered by address. Items may be
    unsaved (preview). A contact's box is labelled with how many items the digest covers.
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
    plans = []
    for address in sorted(per_address):
        entries = per_address[address]
        context = {
            'catalog': catalog, 'items': entries, 'admin_name': submitter_display_name(request.user),
            'cc_address': request.user.email or '',
        }
        subject = render_to_string('notification/intake/added-by-admin-subject.txt', context).strip()
        body = render_to_string('notification/intake/added-by-admin-body.txt', context)
        count = len(entries)
        label = f'{address} ({count} item{"s" if count != 1 else ""})'
        cc = [RecipientGroup('admin', 'You', [request.user.email], fixed=True)] if request.user.email else []
        plans.append(EmailPlan(
            f'contact:{address}', subject, body, html=False,
            to=[RecipientGroup(f'contact:{address}', label, [address])], cc=cc))
    return plans
