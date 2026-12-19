"""Email 2: a master was submitted to a catalog; ask its curators to curate it (ADR 0043)."""
from django.core.mail import send_mail
from django.template.loader import render_to_string

from pipes.catalog.models import CatalogUngroupedScope
from pipes.notification.helpers.intake.submitted import submitter_display_name
from pipes.notification.helpers.shared.curators import curators_for_resource
from pipes.notification.helpers.shared.items import item_detail_url, item_display_name
from pipes.notification.helpers.shared.sender import fail_safe


@fail_safe(lambda subject, body, address: f'curation request email (to={address})')
def _send_one(subject, body, address) -> bool:
    send_mail(subject, body, None, [address])
    return True


@fail_safe(lambda request, item: f'curation request emails (item={item.pk})')
def send_curation_requested_emails(request, item) -> int:
    """Send one message to each active curator of the catalog and of the item's group.

    The submitter is excluded. Returns how many were sent; never raises.
    """
    curators = {}
    # An ungrouped item is curated by the catalog's ungrouped scope (ADR 0022).
    scopes = [item.catalog, item.group]
    if item.group is None:
        scopes.append(CatalogUngroupedScope.objects.filter(catalog=item.catalog).first())
    for resource in scopes:
        if resource is None:
            continue
        for user in curators_for_resource(resource):
            if user.email:
                curators.setdefault(user.email.strip().lower(), user)
    curators.pop((request.user.email or '').strip().lower(), None)
    if not curators:
        return 0
    base = {
        'item_name': item_display_name(item),
        'catalog': item.catalog,
        'group_name': item.group.name if item.group else None,
        'submitter_name': submitter_display_name(request.user),
        'item_url': item_detail_url(request, item),
    }
    sent = 0
    for user in curators.values():
        context = {**base, 'curator_name': user.first_name}
        subject = render_to_string('notification/intake/curation-requested-subject.txt', context).strip()
        body = render_to_string('notification/intake/curation-requested-body.txt', context)
        if _send_one(subject, body, user.email):
            sent += 1
    return sent
