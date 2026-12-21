"""Public-approval confirmation email (ADR 0023, ADR 0042).

`build_public_approval_plan` builds the one message of the item action view, once for the preview
and once after the item has actually been saved with `approved_public=True` (`plan.send_plans`
sends it). It reads the per-catalog item's live copy: the message contains the item's full public
metadata: To the acting curator and every other curator who can see this item (catalog-wide plus the
item's group, or the ungrouped section). With `notify_contacts` (the item newly became public), the
submitter and the item's contacts (`item_contacts`, ADR 0043) are offered in Cc. It has no Bcc.
"""
import logging

from django.template.loader import render_to_string
from django.urls import reverse

from pipes.catalog.models import CatalogUngroupedScope
from pipes.family.helpers.metadata_display import build_metadata_sections
from pipes.family.utils import get_catalog_schema_class, get_kind_label
from pipes.notification.helpers.addresses import unique_addresses
from pipes.notification.helpers.curators import curators_for_resource
from pipes.notification.helpers.item_contacts import item_contacts
from pipes.notification.helpers.plan import EmailPlan, RecipientGroup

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


def build_public_approval_plan(request, item, *, notify_contacts: bool = False) -> EmailPlan | None:
    """The "approved for public" email as ONE message (ADR 0023, ADR 0044).

    To: the approver (ticked by default) and every other curator who can see the item
    (catalog-wide plus the item's group, or the ungrouped section), each only with an address.
    With `notify_contacts` (the item newly became public) the submitter and the item's contacts
    (ADR 0043) are offered in Cc. `item` may be an unsaved in-memory copy (preview). Returns None
    when nobody could receive it.
    """
    approver = unique_addresses([request.user.email or ''])
    to = [RecipientGroup('approver', 'You', approver, default_ticked=True)] if approver else []
    seen = list(approver)
    for user in _resolve_cc_recipients(item, request.user):
        address = unique_addresses([user.email], exclude=seen)
        if not address:
            continue
        seen.extend(address)
        to.append(RecipientGroup(
            f'curator:{address[0].lower()}', user.get_full_name() or user.get_username(), address))
    cc = []
    if notify_contacts:
        submitter = item.created_by
        submitter_email = submitter.email if submitter is not None and submitter.is_active else ''
        submitter_addresses = unique_addresses([submitter_email], exclude=seen)
        if submitter_addresses:
            cc.append(RecipientGroup('submitter', 'Submitter', submitter_addresses))
        contacts = unique_addresses(item_contacts(item.live_metadata), exclude=seen + submitter_addresses)
        if contacts:
            cc.append(RecipientGroup('contacts', 'Item contacts', contacts))
    if not to and not cc:
        logger.warning(
            'No recipient for the public-approval email (user=%s, catalog=%s, item=%s)',
            request.user.pk, item.catalog_id, item.pk,
        )
        return None
    subject, body = _build_message(request, item)
    return EmailPlan('public_approval', subject, body, html=True, to=to, cc=cc)
