from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.models import User
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.helpers.invitations import (
    create_or_update_invitation, effective_status, revoke_invitation, send_invitation,
    update_invitation,
)
from pipes.access.helpers.notify import send_invitation_email
from pipes.access.models import AccessGroup, AccessInvitation, AccessRole, GroupMembership
from pipes.access.utils import user_level_in_group
from pipes.access.views.AccessGroupListView import (
    _section_from_request, _group_list_url, _group_delete_url, _group_update_url,
)


class AccessGroupDetailView(LoginRequiredMixin, View):

    def _get_group_and_level(self, request, pk):
        group = get_object_or_404(AccessGroup, pk=pk)
        level = user_level_in_group(request.user, group)
        return group, level

    def _base_ctx(self, request, group, level):
        section = _section_from_request(request)
        members = group.memberships.select_related('user', 'role').order_by('user__email')
        roles = AccessRole.objects.all().order_by('level')
        invitations = list(group.invitations.select_related('role', 'invited_by').order_by('-created_at'))
        for invitation in invitations:
            invitation.effective_status = effective_status(invitation)
        return {
            'right_sidebar_expanded': True,
            'section': section,
            'group': group,
            'members': members,
            'roles': roles,
            'invitations': invitations,
            'invite_roles': roles,
            'can_manage': level >= 5,
            'can_edit_roles': level >= 5,
            'group_list_url': _group_list_url(section),
            'group_delete_url': _group_delete_url(section, group.pk),
            'group_update_url': _group_update_url(section, group.pk),
        }

    def get(self, request, pk, *args, **kwargs):
        group, level = self._get_group_and_level(request, pk)
        if level == 0:
            return HttpResponseForbidden('You do not have permission to view this group.')
        return render(request, 'access-group-detail.html', self._base_ctx(request, group, level))

    def post_add_member(self, request, pk):
        group, level = self._get_group_and_level(request, pk)
        if level < 5:
            return HttpResponseForbidden()
        user_id = request.POST.get('user_id')
        role_id = request.POST.get('role_id')
        add_error = None
        if user_id and role_id:
            try:
                user = User.objects.get(pk=user_id)
                role = AccessRole.objects.get(pk=role_id)
                _, created = GroupMembership.objects.get_or_create(
                    user=user, group=group, defaults={'role': role}
                )
                if not created:
                    add_error = f'{user.email} is already a member of this group.'
            except (User.DoesNotExist, AccessRole.DoesNotExist):
                add_error = 'Invalid user or role.'
        else:
            add_error = 'A role must be selected.'
        ctx = self._base_ctx(request, group, level)
        if add_error:
            ctx['error'] = add_error
        if request.headers.get('HX-Request'):
            return render(request, 'access-group-members-partial.html', ctx)
        return render(request, 'access-group-detail.html', ctx)

    def post_remove_member(self, request, pk, uid):
        group, level = self._get_group_and_level(request, pk)
        if level < 5:
            return HttpResponseForbidden()
        GroupMembership.objects.filter(user_id=uid, group=group).delete()
        ctx = self._base_ctx(request, group, level)
        if request.headers.get('HX-Request'):
            return render(request, 'access-group-members-partial.html', ctx)
        return render(request, 'access-group-detail.html', ctx)

    def post_invite(self, request, pk, invitation_pk=None):
        group, level = self._get_group_and_level(request, pk)
        if level < 5:
            return HttpResponseForbidden()
        email = request.POST.get('email', '').strip()
        role_id = request.POST.get('role_id')
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        organization = request.POST.get('organization', '').strip()
        invite_error = None
        if not email:
            invite_error = 'An email address is required.'
        else:
            role = None
            if role_id:
                try:
                    role = AccessRole.objects.get(pk=role_id)
                except AccessRole.DoesNotExist:
                    invite_error = 'Invalid role.'
            if invite_error is None:
                invitation, invite_error = create_or_update_invitation(
                    email, group=group, role=role, invited_by=request.user,
                    first_name=first_name, last_name=last_name, organization=organization,
                )
        ctx = self._base_ctx(request, group, level)
        if invite_error:
            ctx['invite_error'] = invite_error
        if request.headers.get('HX-Request'):
            return render(request, 'partials/group-invitations-panel.html', ctx)
        return render(request, 'access-group-detail.html', ctx)

    def post_invite_send(self, request, pk, invitation_pk):
        group, level = self._get_group_and_level(request, pk)
        if level < 5:
            return HttpResponseForbidden()
        invitation = get_object_or_404(AccessInvitation, pk=invitation_pk, group=group)
        invite_error = send_invitation(invitation)
        if invite_error is None and not send_invitation_email(request, invitation):
            invite_error = 'Invitation created, but the email failed to send — try resending'
        ctx = self._base_ctx(request, group, level)
        if invite_error:
            ctx['invite_error'] = invite_error
        if request.headers.get('HX-Request'):
            return render(request, 'partials/group-invitations-panel.html', ctx)
        return render(request, 'access-group-detail.html', ctx)

    def post_invite_revoke(self, request, pk, invitation_pk):
        group, level = self._get_group_and_level(request, pk)
        if level < 5:
            return HttpResponseForbidden()
        invitation = get_object_or_404(AccessInvitation, pk=invitation_pk, group=group)
        invite_error = revoke_invitation(invitation)
        ctx = self._base_ctx(request, group, level)
        if invite_error:
            ctx['invite_error'] = invite_error
        if request.headers.get('HX-Request'):
            return render(request, 'partials/group-invitations-panel.html', ctx)
        return render(request, 'access-group-detail.html', ctx)

    def post_invite_update(self, request, pk, invitation_pk):
        group, level = self._get_group_and_level(request, pk)
        if level < 5:
            return HttpResponseForbidden()
        invitation = get_object_or_404(AccessInvitation, pk=invitation_pk, group=group)
        role_id = request.POST.get('role_id')
        role = None
        update_error = None
        if role_id:
            try:
                role = AccessRole.objects.get(pk=role_id)
            except AccessRole.DoesNotExist:
                update_error = 'Invalid role.'
        if update_error is None:
            update_error = update_invitation(invitation, group=group, role=role)
        ctx = self._base_ctx(request, group, level)
        if update_error:
            ctx['invite_error'] = update_error
        if request.headers.get('HX-Request'):
            return render(request, 'partials/group-invitations-panel.html', ctx)
        return render(request, 'access-group-detail.html', ctx)
