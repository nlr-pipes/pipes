"""Public-approval confirmation email sender (see ADR 0023/0024 context —
Task 2 of the 2026-11-02 catalog-item-public-approval-email plan).

`send_public_approval_email` is the pure sender invoked by the curate view
once an item has actually been saved with `approved_public=True`: it emails
the acting curator a confirmation containing the item's full public
metadata, Cc's every other curator who can see this item (catalog-wide plus
any CatalogGroup the item belongs to), and Bcc's the PIPES team.
"""
import logging

from django.conf import settings
from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.urls import reverse

from pipes.catalog.helpers.notify import _curators_for_resource
from pipes.family.utils import get_catalog_schema_class, get_kind_label
from pipes.family.helpers.metadata_display import build_metadata_sections

logger = logging.getLogger(__name__)


def _item_display_name(item) -> str:
    """Resolve a CatalogItem's display name: metadata.display_name ->
    metadata.name -> entity.name. Mirrors notify.py:_item_display_name,
    which takes a CatalogCurationItem instead of a CatalogItem directly."""
    metadata = item.entity_version.metadata or {}
    return metadata.get('display_name') or metadata.get('name') or item.entity.name


def _resolve_cc_recipients(catalog, item, acting_user):
    """Union of catalog-wide curators and the curators of every CatalogGroup
    (within this catalog) the item belongs to, deduplicated by user pk, minus
    the acting user, minus any blank-email user."""
    recipients_by_pk = {}
    for user in _curators_for_resource(catalog):
        recipients_by_pk[user.pk] = user
    for group in item.catalog_groups.filter(catalog=catalog):
        for user in _curators_for_resource(group):
            recipients_by_pk[user.pk] = user
    recipients_by_pk.pop(acting_user.pk, None)
    return [u for u in recipients_by_pk.values() if u.email]


def send_public_approval_email(request, catalog, item, curation_item) -> bool:
    """Send the "approved for public" confirmation email. Returns True only
    on an actual successful send; returns False (never raises) when the send
    is skipped (acting user has a blank email) or fails for any reason."""
    if not request.user.email:
        logger.warning(
            'Skipping public-approval email: user %s has no email (catalog=%s, item=%s)',
            request.user.pk, catalog.pk, item.pk,
        )
        return False

    try:
        schema_class = get_catalog_schema_class(item.entity.family, item.entity.kind)
        sections = build_metadata_sections(item.entity_version.metadata, schema_class)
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
        body = render_to_string('catalog-item-public-approval-email.html', context)
        subject_item_name = ' '.join(item_name.split())
        subject = f'[PIPES] {subject_item_name} approved for public — {catalog.name}'
        cc = _resolve_cc_recipients(catalog, item, request.user)

        email = EmailMessage(
            subject, body, None, [request.user.email],
            cc=[u.email for u in cc], bcc=[settings.PIPES_TEAM_EMAIL],
        )
        email.content_subtype = 'html'
        email.send()
        return True
    except Exception:
        logger.exception(
            'Failed to send public-approval email (user=%s, catalog=%s, item=%s)',
            request.user.pk, catalog.pk, item.pk,
        )
        return False
