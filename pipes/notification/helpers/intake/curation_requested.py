"""Email 2: a master was submitted to a catalog; ask its curators to curate it (ADR 0043)."""
from django.core.mail import send_mail
from django.template.loader import render_to_string

from pipes.catalog.models import CatalogUngroupedScope
from pipes.notification.helpers.intake.submitted import submitter_display_name
from pipes.notification.helpers.curators import curators_for_resource
from pipes.notification.helpers.items import item_detail_url, item_display_name
from pipes.notification.helpers.sender import fail_safe


@fail_safe(lambda subject, body, addresses: f'curation request email (to={addresses})')
def _send(subject, body, addresses) -> bool:
    send_mail(subject, body, None, addresses)
    return True


@fail_safe(lambda request, item: f'curation request emails (item={item.pk})')
def send_curation_requested_emails(request, item) -> int:
    """Send ONE message to every active curator of the catalog and of the item's group.

    All curators are in the To line and named in the body, so each knows who else
    was asked and that one of them can take it. The submitter is excluded.
    Returns the number of messages sent (0 or 1); never raises.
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
    context = {
        'item_name': item_display_name(item),
        'catalog': item.catalog,
        'group_name': item.group.name if item.group else None,
        'submitter_name': submitter_display_name(request.user),
        'item_url': item_detail_url(request, item),
        'curators': [
            {'name': user.get_full_name() or user.get_username(), 'email': user.email}
            for user in curators.values()
        ],
    }
    subject = ' '.join(render_to_string('notification/intake/curation-requested-subject.txt', context).split())
    body = render_to_string('notification/intake/curation-requested-body.txt', context)
    return 1 if _send(subject, body, [user.email for user in curators.values()]) else 0
