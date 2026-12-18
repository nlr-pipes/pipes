from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.views import View

from pipes.access.helpers.invitations import (
    create_or_update_invitation, revoke_invitation, mark_invitation_sent, update_invitation,
)
from pipes.notification.helpers.invitation.access_invitation import send_invitation_email
from pipes.access.models import AccessGroup, AccessInvitation, AccessRole, GroupResourceBinding
from pipes.access.utils import user_has_role_on_object, user_is_admin_on_every_binding
from pipes.catalog.models import Catalog
from pipes.catalog.helpers.utils import render_catalog_collaborators


class CatalogCollaboratorInvitationView(LoginRequiredMixin, View):
    """Bundles create/send/revoke/update invitation actions for a Catalog's collaborator groups.

    Gated on resource-admin (Catalog, min_level=5) — not group-internal-admin — mirroring
    `CatalogCollaboratorMemberView`'s existing member-management gate, so a Catalog Admin
    can invite into any group bound to the catalog, even one they do not themselves belong to.

    `gid` is always re-validated against a GroupResourceBinding on this specific catalog.
    """

    def _get_catalog_and_group(self, request, pk, gid):
        catalog = get_object_or_404(Catalog, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=5):
            return catalog, None, HttpResponseForbidden()
        group = get_object_or_404(AccessGroup, pk=gid)
        ct = ContentType.objects.get_for_model(Catalog)
        if not GroupResourceBinding.objects.filter(group=group, content_type=ct, object_id=catalog.pk).exists():
            return catalog, None, HttpResponseForbidden()
        # Same escalation guard as member management: inviting into a group changes
        # access on every resource that group reaches, not just this catalog.
        if not user_is_admin_on_every_binding(request.user, group, excluding_resource=catalog):
            return catalog, None, HttpResponseForbidden()
        return catalog, group, None

    def _render(self, request, catalog, error=None):
        template_name = (
            'partials/curation-section-access.html' if request.POST.get('_render') == 'inline' else None
        )
        return render_catalog_collaborators(request, catalog, error=error, template_name=template_name)

    def post_create(self, request, pk, gid):
        catalog, group, forbidden = self._get_catalog_and_group(request, pk, gid)
        if forbidden:
            return forbidden

        email = request.POST.get('email', '').strip()
        role_id = request.POST.get('role_id')
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        organization = request.POST.get('organization', '').strip()

        if not email:
            return self._render(request, catalog, error='An email address is required.')

        role = None
        if role_id:
            try:
                role = AccessRole.objects.get(pk=role_id)
            except AccessRole.DoesNotExist:
                return self._render(request, catalog, error='Invalid role.')

        _, error = create_or_update_invitation(
            email, group=group, role=role, invited_by=request.user,
            first_name=first_name, last_name=last_name, organization=organization,
        )
        return self._render(request, catalog, error=error)

    def post_send(self, request, pk, gid, invitation_pk):
        catalog, group, forbidden = self._get_catalog_and_group(request, pk, gid)
        if forbidden:
            return forbidden

        invitation = get_object_or_404(AccessInvitation, pk=invitation_pk, group=group)
        error = mark_invitation_sent(invitation)
        if error is None and not send_invitation_email(request, invitation):
            error = 'Invitation created, but the email failed to send — try resending'
        return self._render(request, catalog, error=error)

    def post_revoke(self, request, pk, gid, invitation_pk):
        catalog, group, forbidden = self._get_catalog_and_group(request, pk, gid)
        if forbidden:
            return forbidden

        invitation = get_object_or_404(AccessInvitation, pk=invitation_pk, group=group)
        error = revoke_invitation(invitation)
        return self._render(request, catalog, error=error)

    def post_update(self, request, pk, gid, invitation_pk):
        catalog, group, forbidden = self._get_catalog_and_group(request, pk, gid)
        if forbidden:
            return forbidden

        invitation = get_object_or_404(AccessInvitation, pk=invitation_pk, group=group)
        role_id = request.POST.get('role_id')
        role = None
        if role_id:
            try:
                role = AccessRole.objects.get(pk=role_id)
            except AccessRole.DoesNotExist:
                return self._render(request, catalog, error='Invalid role.')

        error = update_invitation(invitation, group=group, role=role)
        return self._render(request, catalog, error=error)
