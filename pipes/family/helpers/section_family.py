"""Per-section default family (ADR 0011).

Opening a section's landing page sets the session's active family to that
section's default: My Catalog (`/catalog-space/`) uses GSC, My Project
(`/project-space/`) uses Default. The family switcher still works on those pages:
`SetFamilyView` records the page it redirects back to, and the landing page
skips its default on that one request.
"""
from urllib.parse import urlparse

from pipes.family.models import Family

SESSION_KEY = 'active_family'
SWITCHED_TO_KEY = 'family_switched_to'

CATALOG_DEFAULT_FAMILY = 'gsc'
PROJECT_DEFAULT_FAMILY = 'default'


def mark_family_switched(request, redirect_to):
    """Remember the path SetFamilyView redirects to after a switch."""
    request.session[SWITCHED_TO_KEY] = urlparse(redirect_to).path


def apply_section_family(request, family_name):
    """Make `family_name` the active family for a section landing page.

    Skipped for anonymous visitors, on the redirect that follows a family switch
    to this same page, and when `family_name` is not a registered family."""
    if not request.user.is_authenticated:
        return
    if request.session.pop(SWITCHED_TO_KEY, None) == request.path:
        return
    if request.session.get(SESSION_KEY) == family_name:
        return
    if Family.objects.filter(name=family_name).exists():
        request.session[SESSION_KEY] = family_name
