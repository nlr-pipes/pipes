"""Email 1: a master was submitted to a catalog; tell the submitter, Cc the item's contacts (ADR 0043, ADR 0044)."""
from django.template.loader import render_to_string

from pipes.notification.helpers.addresses import unique_addresses
from pipes.notification.helpers.item_contacts import item_contacts
from pipes.notification.helpers.items import item_detail_url, item_display_name
from pipes.notification.helpers.plan import EmailPlan, RecipientGroup

KIND_LABELS = {'catalog_model': 'Model', 'catalog_dataset': 'Dataset'}


def submitter_display_name(user) -> str:
    return user.get_full_name() or user.email or user.get_username()


def build_submitted_plan(request, item, submitter_fixed=True) -> EmailPlan | None:
    """The submission confirmation: To the submitter, Cc the item's contacts.

    The submitter is always emailed (fixed) unless `submitter_fixed` is False, which a
    superuser's notification controls use so the submitter can be unticked too (ADR 0044).

    When the submitter has no email address the contacts are the To line instead.
    `item` may be unsaved (preview). Returns None when nobody could receive it.
    """
    submitter = unique_addresses([request.user.email or ''])
    contacts = unique_addresses(item_contacts(item.pending_metadata), exclude=submitter)
    contacts_group = RecipientGroup('contacts', 'Item contacts', contacts)
    if submitter:
        to = [RecipientGroup('submitter', 'You', submitter, fixed=submitter_fixed)]
        cc = [contacts_group] if contacts else []
    else:
        to, cc = ([contacts_group], []) if contacts else ([], [])
    if not to:
        return None
    context = {
        'item_name': item_display_name(item),
        'catalog': item.catalog,
        'group_name': item.group.name if item.group else None,
        'kind_label': KIND_LABELS.get(item.entity.kind, item.entity.kind),
        'pre_approved_public': item.pre_approved_public,
        'submitter_name': submitter_display_name(request.user),
        'item_url': item_detail_url(request, item),
        'cc_addresses': contacts if submitter else [],
    }
    subject = ' '.join(render_to_string('notification/intake/submitted-subject.txt', context).split())
    body = render_to_string('notification/intake/submitted-body.txt', context)
    return EmailPlan('submitted', subject, body, html=False, to=to, cc=cc)
