from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from pipes.access.helpers.invitations import (
    create_or_update_invitation, effective_status, revoke_invitation, mark_invitation_sent,
    update_invitation,
)
from pipes.notification.helpers.invitation.access_invitation import send_invitation_email
from pipes.access.models import AccessGroup, AccessInvitation, AccessRole


class AccessInvitationListView(LoginRequiredMixin, View):
    """Global, superuser-only list of every invitation in the system.

    The one entry point that can create a "bare" invitation (no group at all)
    and can edit an existing invitation's group (attach/clear) in addition to
    its role.
    """

    def _list_url(self):
        return reverse('access_invitation_list')

    def get(self, request, *args, **kwargs):
        if not request.user.is_superuser:
            return HttpResponseForbidden('You do not have permission to view this page.')
        invitations = list(
            AccessInvitation.objects.select_related('group', 'role', 'invited_by').order_by('-created_at')
        )
        for invitation in invitations:
            invitation.effective_status = effective_status(invitation)
        ctx = {
            'right_sidebar_expanded': True,
            'invitations': invitations,
            'groups': AccessGroup.objects.all().order_by('name'),
            'roles': AccessRole.objects.all().order_by('level'),
        }
        return render(request, 'access-invitation-list.html', ctx)

    def post_invite(self, request):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        email = request.POST.get('email', '').strip()
        group_id = request.POST.get('group_id')
        role_id = request.POST.get('role_id')
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        organization = request.POST.get('organization', '').strip()
        invite_error = None
        if not email:
            invite_error = 'An email address is required.'
        else:
            group = None
            role = None
            if group_id:
                try:
                    group = AccessGroup.objects.get(pk=group_id)
                except AccessGroup.DoesNotExist:
                    invite_error = 'Invalid group.'
            if invite_error is None and role_id:
                try:
                    role = AccessRole.objects.get(pk=role_id)
                except AccessRole.DoesNotExist:
                    invite_error = 'Invalid role.'
            if invite_error is None:
                _invitation, invite_error = create_or_update_invitation(
                    email, group=group, role=role, invited_by=request.user,
                    first_name=first_name, last_name=last_name, organization=organization,
                )
        if invite_error:
            messages.error(request, invite_error)
        else:
            messages.success(request, f'Invitation created for {email}.')
        return redirect(self._list_url())

    def post_invite_send(self, request, invitation_pk):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        invitation = get_object_or_404(AccessInvitation, pk=invitation_pk)
        invite_error = mark_invitation_sent(invitation)
        if invite_error:
            messages.error(request, invite_error)
        elif not send_invitation_email(request, invitation):
            messages.error(request, 'Invitation created, but the email failed to send — try resending')
        else:
            messages.success(request, f'Invitation sent to {invitation.email}.')
        return redirect(self._list_url())

    def post_invite_revoke(self, request, invitation_pk):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        invitation = get_object_or_404(AccessInvitation, pk=invitation_pk)
        invite_error = revoke_invitation(invitation)
        if invite_error:
            messages.error(request, invite_error)
        else:
            messages.success(request, f'Invitation to {invitation.email} revoked.')
        return redirect(self._list_url())

    def post_invite_update(self, request, invitation_pk):
        if not request.user.is_superuser:
            return HttpResponseForbidden()
        invitation = get_object_or_404(AccessInvitation, pk=invitation_pk)
        group_id = request.POST.get('group_id', '')
        role_id = request.POST.get('role_id', '')
        update_error = None
        group = None
        role = None
        if group_id:
            try:
                group = AccessGroup.objects.get(pk=group_id)
            except AccessGroup.DoesNotExist:
                update_error = 'Invalid group.'
        if update_error is None and role_id:
            try:
                role = AccessRole.objects.get(pk=role_id)
            except AccessRole.DoesNotExist:
                update_error = 'Invalid role.'
        if update_error is None:
            update_error = update_invitation(invitation, group=group, role=role)
        if update_error:
            messages.error(request, update_error)
        else:
            messages.success(request, f'Invitation to {invitation.email} updated.')
        return redirect(self._list_url())
