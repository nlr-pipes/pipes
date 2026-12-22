"""Public-approval confirmation email (ADR 0023, ADR 0042).

`build_public_approval_plan` builds the one message of the item action view, once for the preview
and once after the item has actually been saved with `approved_public=True` (`plan.send_plans`
sends it). It reads the per-catalog item's live copy: the message contains the item's full public
metadata. To the item's contacts (`item_contacts`, ADR 0043) when the item newly became public; Cc
the approver, the submitter, the other catalog admins and the curators who can see the item. It has
no Bcc.
"""
import logging

from django.template.loader import render_to_string
from django.urls import reverse

from pipes.catalog.models import CatalogUngroupedScope
from pipes.family.helpers.metadata_display import build_metadata_sections
from pipes.family.utils import get_catalog_schema_class, get_kind_label
from pipes.notification.helpers.addresses import unique_addresses
from pipes.notification.helpers.curators import admins_for_resource, curators_for_resource
from pipes.notification.helpers.item_contacts import item_contacts
from pipes.notification.helpers.plan import EmailPlan, RecipientGroup

logger = logging.getLogger(__name__)


def _item_display_name(item) -> str:
    """metadata.display_name -> metadata.name -> entity.name, read from the live copy."""
    metadata = item.live_metadata or {}
    return metadata.get('display_name') or metadata.get('name') or item.entity.name


def _section(item):
    """The item's own section: its group, or the ungrouped section (ADR 0022)."""
    return item.group if item.group_id is not None else (
        CatalogUngroupedScope.objects.filter(catalog=item.catalog).first())


def _holders(item, lookup):
    """Users `lookup` finds on the catalog and on the item's section, deduplicated by pk."""
    by_pk = {user.pk: user for user in lookup(item.catalog)}
    section = _section(item)
    if section is not None:
        by_pk.update({user.pk: user for user in lookup(section)})
    return list(by_pk.values())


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

    To: the item's contacts (ADR 0043), only when the item newly became public (`notify_contacts`);
    with no contacts, the approver. Cc: the approver when there are contacts, the submitter (newly
    public only), the other catalog admins and the curators of the catalog and of the item's group or
    ungrouped section, each only with an address. When no To address is chosen the chosen Cc addresses
    become the To line (`send_plans`).
    `item` may be an unsaved in-memory copy (preview). Returns None when nobody could receive it.
    """
    seen = []

    def person(key, label, role, address, **kwargs):
        addresses = unique_addresses([address or ''], exclude=seen)
        if not addresses:
            return None
        seen.extend(addresses)
        return RecipientGroup(key, label, addresses, role=role, **kwargs)

    approver = person('approver', 'You', 'Approver', request.user.email, default_ticked=True)
    cc = []
    to = []
    if notify_contacts:
        submitter = item.created_by
        if submitter is not None and submitter.is_active:
            group = person('submitter', submitter.get_full_name() or submitter.get_username(),
                           'Submitter', submitter.email)
            if group:
                cc.append(group)
        contacts = unique_addresses(item_contacts(item.live_metadata), exclude=seen)
        if contacts:
            seen.extend(contacts)
            to.append(RecipientGroup('contacts', 'Item contacts', contacts, role='Contact'))
    # With contacts the approver is Cc'd; with none the approver is the one To recipient.
    if approver:
        (cc if to else to).insert(0, approver)
    for role, lookup in (('Admin', admins_for_resource), ('Curator', curators_for_resource)):
        for user in _holders(item, lookup):
            if user.pk == request.user.pk:
                continue
            group = person(f'{role.lower()}:{user.pk}', user.get_full_name() or user.get_username(),
                           role, user.email)
            if group:
                cc.append(group)
    if not to and not cc:
        logger.warning(
            'No recipient for the public-approval email (user=%s, catalog=%s, item=%s)',
            request.user.pk, item.catalog_id, item.pk,
        )
        return None
    subject, body = _build_message(request, item)
    return EmailPlan('public_approval', subject, body, html=True, to=to, cc=cc)


def preview_context(plan: EmailPlan, item) -> dict:
    """What `notification/approval/_approval_preview.html` needs besides the mode: the To and Cc
    sections (a section with no one is left out), the catalog and the item's name."""
    contacts = any(group.key == 'contacts' for group in plan.to)
    parts = [
        {'section': 'to', 'label': 'To', 'groups': plan.to,
         'hint': "The item's contacts, told that it is now public." if contacts else 'You, as the approver.'},
        {'section': 'cc', 'label': 'Cc', 'groups': plan.cc,
         'hint': ('You, the submitter, the other catalog admins and the curators.' if contacts
                  else 'The submitter, the other catalog admins and the curators.')},
    ]
    return {'plan': plan, 'catalog': item.catalog, 'item_name': _item_display_name(item),
            'parts': [part for part in parts if part['groups']]}
