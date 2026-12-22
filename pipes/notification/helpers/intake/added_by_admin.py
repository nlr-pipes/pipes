"""Email 3: a catalog admin added masters to a catalog; one email per added item, to that item's contacts (ADR 0043, ADR 0044)."""
from collections.abc import Sequence

from django.template.loader import render_to_string

from pipes.notification.helpers.addresses import unique_addresses
from pipes.notification.helpers.intake.submitted import KIND_LABELS, submitter_display_name
from pipes.notification.helpers.item_contacts import item_contacts
from pipes.notification.helpers.items import item_detail_url, item_display_name
from pipes.notification.helpers.plan import EmailPlan, RecipientGroup


def build_added_by_admin_plans(request, catalog, items: Sequence) -> list[EmailPlan]:
    """One plan per added item: To the item's contacts, the acting admin Cc'd.

    Contacts of different items never share an email, and one person who is a contact of two
    items gets two emails. Each contact is its own choice, scoped to the item (`e<entity pk>`),
    so the same address can be ticked for one item and not another. The acting admin is never
    in To but is a fixed Cc on every plan (when they have an email address). An item with no
    contact gets no plan. Items may be unsaved (preview).
    """
    own = (request.user.email or '').strip().lower()
    cc = [RecipientGroup('admin', 'You', [request.user.email], fixed=True)] if request.user.email else []
    plans = []
    for item in items:
        contacts = unique_addresses(item_contacts(item.pending_metadata), exclude=[own])
        if not contacts:
            continue
        name = item_display_name(item)
        context = {
            'item_name': name,
            'kind_label': KIND_LABELS.get(item.entity.kind, item.entity.kind),
            'group_name': item.group.name if item.group else None,
            'item_url': item_detail_url(request, item),
            'catalog': catalog, 'admin_name': submitter_display_name(request.user),
            'cc_address': request.user.email or '',
        }
        subject = render_to_string('notification/intake/added-by-admin-subject.txt', context).strip()
        body = render_to_string('notification/intake/added-by-admin-body.txt', context)
        scope = f'e{item.entity_id}'
        plans.append(EmailPlan(
            f'item:{item.entity_id}', subject, body, html=False,
            to=[RecipientGroup(f'contact:{scope}:{address}', address, [address], scope=scope) for address in contacts],
            cc=cc))
    return plans
