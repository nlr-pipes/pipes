"""Public-approval confirmation email (ADR 0023, ADR 0042).

`send_public_approval_email` is the sender invoked by the item action view
once an item has actually been saved with `approved_public=True`; it reads the
per-catalog item's live copy: it emails the acting curator a confirmation containing the item's full public
metadata, Cc's every other curator who can see this item (catalog-wide plus
any CatalogGroup the item belongs to). It has no Bcc.

With `notify_contacts` (the item newly became public), the submitter and each contact of
the live copy (`item_contacts`, ADR 0043) also get their own copy of the same email.
"""
import logging

from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.urls import reverse

from pipes.catalog.models import CatalogUngroupedScope
from pipes.family.helpers.metadata_display import build_metadata_sections
from pipes.family.utils import get_catalog_schema_class, get_kind_label
from pipes.notification.helpers.addresses import unique_addresses
from pipes.notification.helpers.curators import curators_for_resource
from pipes.notification.helpers.item_contacts import item_contacts
from pipes.notification.helpers.sender import fail_safe

logger = logging.getLogger(__name__)


def _item_display_name(item) -> str:
    """metadata.display_name -> metadata.name -> entity.name, read from the live copy."""
    metadata = item.live_metadata or {}
    return metadata.get('display_name') or metadata.get('name') or item.entity.name


def _resolve_cc_recipients(item, acting_user):
    """Union of the catalog-wide curators and the curators of the item's own section
    (its group, or the ungrouped section for an ungrouped item, ADR 0022), deduplicated
    by user pk, minus the acting user and any blank-email user."""
    recipients_by_pk = {}
    for user in curators_for_resource(item.catalog):
        recipients_by_pk[user.pk] = user
    section = item.group if item.group_id is not None else (
        CatalogUngroupedScope.objects.filter(catalog=item.catalog).first())
    if section is not None:
        for user in curators_for_resource(section):
            recipients_by_pk[user.pk] = user
    recipients_by_pk.pop(acting_user.pk, None)
    return [u for u in recipients_by_pk.values() if u.email]


def _build_message(request, item):
    """Subject and HTML body of the approval email for `item`'s live copy."""
    catalog = item.catalog
    schema_class = get_catalog_schema_class(item.entity.family, item.entity.kind)
    sections = build_metadata_sections(item.live_metadata or {}, schema_class)
    browse_url = request.build_absolute_uri(reverse('catalog_browse', kwargs={'pk': catalog.pk}))
    detail_url_name = 'mycatalog_model_detail' if item.entity.kind == 'catalog_model' else 'mycatalog_dataset_detail'
    detail_url = request.build_absolute_uri(reverse(detail_url_name, kwargs={'pk': item.pk}))
    item_name = _item_display_name(item)
    kind_label = get_kind_label(item.entity.family, item.entity.kind)

    context = {
        'catalog': catalog,
        'item': item,
        'item_name': item_name,
        'kind_label': kind_label,
        'sections': sections,
        'browse_url': browse_url,
        'detail_url': detail_url,
    }
    body = render_to_string('notification/approval/public-approval.html', context)
    subject_item_name = ' '.join(item_name.split())
    subject = f'[PIPES] {subject_item_name} approved for public — {catalog.name}'
    return subject, body


@fail_safe(lambda request, item: (
    f'public-approval email (user={request.user.pk}, catalog={item.catalog_id}, item={item.pk})'))
def _send_to_approver(request, item) -> bool:
    """To the acting user, Cc the other curators. False when skipped (blank email)."""
    catalog = item.catalog
    if not request.user.email:
        logger.warning(
            'Skipping public-approval email: user %s has no email (catalog=%s, item=%s)',
            request.user.pk, catalog.pk, item.pk,
        )
        return False
    subject, body = _build_message(request, item)
    cc = _resolve_cc_recipients(item, request.user)

    email = EmailMessage(
        subject, body, None, [request.user.email],
        cc=[u.email for u in cc],
    )
    email.content_subtype = 'html'
    email.send()
    return True


@fail_safe(lambda subject, body, address: f'public-approval contact copy (to={address})')
def _send_contact_copy(subject, body, address) -> bool:
    email = EmailMessage(subject, body, None, [address])
    email.content_subtype = 'html'
    email.send()
    return True


@fail_safe(lambda request, item: f'public-approval contact copies (item={item.pk})')
def _send_to_contacts(request, item) -> bool:
    """One copy per person who is not the approver and not already a Cc: the submitter
    (the user who added the item to this catalog, when active) and the item's contacts."""
    already = [request.user.email or ''] + [u.email for u in _resolve_cc_recipients(item, request.user)]
    submitter = item.created_by
    submitter_email = submitter.email if submitter is not None and submitter.is_active else ''
    contacts = unique_addresses([submitter_email], item_contacts(item.live_metadata), exclude=already)
    if not contacts:
        return True
    subject, body = _build_message(request, item)
    return all([_send_contact_copy(subject, body, address) for address in contacts])


def send_public_approval_email(request, item, *, notify_contacts: bool = False) -> bool:
    """Send the "approved for public" confirmation email. Returns True only
    on an actual successful send to the approver; returns False when that send is
    skipped (acting user has a blank email) or fails. Never raises. With
    `notify_contacts`, the submitter and the item's contacts are emailed separately and do not
    change the return value."""
    sent = _send_to_approver(request, item)
    if notify_contacts:
        _send_to_contacts(request, item)
    return sent
