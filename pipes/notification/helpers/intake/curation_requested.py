"""Email 2: a master was submitted to a catalog; ask its curators to curate it (ADR 0043)."""
from django.template.loader import render_to_string

from pipes.catalog.models import CatalogUngroupedScope
from pipes.notification.helpers.intake.submitted import submitter_display_name
from pipes.notification.helpers.curators import curators_for_resource
from pipes.notification.helpers.items import item_detail_url, item_display_name
from pipes.notification.helpers.plan import EmailPlan, RecipientGroup


def build_curation_requested_plan(request, item) -> EmailPlan | None:
    """ONE message to the active curators of the catalog and of the item's group.

    Every curator PIPES found is named in the body, so each knows who else was asked and
    that one of them can take it; which of them are in To is the sender's choice (ADR 0044).
    The submitter is excluded. `item` may be unsaved (preview). None when there is nobody.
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
        return None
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
    to = [RecipientGroup(f'curator:{key}', context_name(user), [user.email]) for key, user in curators.items()]
    return EmailPlan('curation_requested', subject, body, html=False, to=to, preview_body=False)


def context_name(user) -> str:
    return user.get_full_name() or user.get_username()
