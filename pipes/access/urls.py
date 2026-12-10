from django.contrib.auth.decorators import login_required
from django.urls import path
from django.views.decorators.http import require_POST

from .views import (
    AccessRoleListView,
    AccessGroupListView,
    AccessGroupCreateView,
    AccessGroupDetailView,
    AccessGroupUpdateView,
    AccessGroupDeleteView,
    AccessGroupMemberRoleUpdateView,
    AccessInvitationListView,
    UserSearchView,
)
from .views.AccessGroupDetailView import AccessGroupDetailView as _AGDetail
from .views.AccessInvitationListView import AccessInvitationListView as _AILView


@login_required
def _add_member(request, pk):
    return _AGDetail().post_add_member(request, pk)


@login_required
def _remove_member(request, pk, uid):
    return _AGDetail().post_remove_member(request, pk, uid)


@login_required
@require_POST
def _invite_create(request, pk):
    return _AGDetail().post_invite(request, pk)


@login_required
@require_POST
def _invite_send(request, pk, invitation_pk):
    return _AGDetail().post_invite_send(request, pk, invitation_pk)


@login_required
@require_POST
def _invite_revoke(request, pk, invitation_pk):
    return _AGDetail().post_invite_revoke(request, pk, invitation_pk)


@login_required
@require_POST
def _invite_update(request, pk, invitation_pk):
    return _AGDetail().post_invite_update(request, pk, invitation_pk)


@login_required
@require_POST
def _global_invite_create(request):
    return _AILView().post_invite(request)


@login_required
@require_POST
def _global_invite_send(request, invitation_pk):
    return _AILView().post_invite_send(request, invitation_pk)


@login_required
@require_POST
def _global_invite_revoke(request, invitation_pk):
    return _AILView().post_invite_revoke(request, invitation_pk)


@login_required
@require_POST
def _global_invite_update(request, invitation_pk):
    return _AILView().post_invite_update(request, invitation_pk)


urlpatterns = [
    # Standalone Access management (reached via the collaborators panel's
    # "Manage your groups" fallback link; no dedicated top-nav entry point
    # since the left sidebar took over navigation)
    path('access/roles/', AccessRoleListView.as_view(), name='access_role_list'),
    path('access/groups/', AccessGroupListView.as_view(), name='access_group_list'),
    path('access/groups/create/', AccessGroupCreateView.as_view(), name='access_group_create'),
    path('access/groups/<int:pk>/', AccessGroupDetailView.as_view(), name='access_group_detail'),
    path('access/groups/<int:pk>/edit/', AccessGroupUpdateView.as_view(), name='access_group_update'),
    path('access/groups/<int:pk>/delete/', AccessGroupDeleteView.as_view(), name='access_group_delete'),

    # Section-agnostic sub-routes (HTMX member management — no section context needed)
    path('access/groups/<int:pk>/members/add/', _add_member, name='access_group_member_add'),
    path('access/groups/<int:pk>/members/<int:uid>/remove/', _remove_member, name='access_group_member_remove'),
    path('access/groups/<int:pk>/members/<int:uid>/role/', AccessGroupMemberRoleUpdateView.as_view(), name='access_group_member_role_update'),
    path('access/users/search/', UserSearchView.as_view(), name='access_user_search'),

    path('access/groups/<int:pk>/invitations/create/', _invite_create, name='access_group_invite_create'),
    path('access/groups/<int:pk>/invitations/<int:invitation_pk>/send/', _invite_send, name='access_group_invite_send'),
    path('access/groups/<int:pk>/invitations/<int:invitation_pk>/revoke/', _invite_revoke, name='access_group_invite_revoke'),
    path('access/groups/<int:pk>/invitations/<int:invitation_pk>/update/', _invite_update, name='access_group_invite_update'),

    # Global superuser-only invitation list (not scoped to any one group;
    # the only place a "bare" invitation with no group can be created)
    path('access/invitations/', AccessInvitationListView.as_view(), name='access_invitation_list'),
    path('access/invitations/create/', _global_invite_create, name='access_invitation_create'),
    path('access/invitations/<int:invitation_pk>/send/', _global_invite_send, name='access_invitation_send'),
    path('access/invitations/<int:invitation_pk>/revoke/', _global_invite_revoke, name='access_invitation_revoke'),
    path('access/invitations/<int:invitation_pk>/update/', _global_invite_update, name='access_invitation_update'),

    # MyProject-scoped Settings
    path('project-space/roles/', AccessRoleListView.as_view(), name='myproject_access_role_list'),
    path('project-space/groups/', AccessGroupListView.as_view(), name='myproject_access_group_list'),
    path('project-space/groups/create/', AccessGroupCreateView.as_view(), name='myproject_access_group_create'),
    path('project-space/groups/<int:pk>/', AccessGroupDetailView.as_view(), name='myproject_access_group_detail'),
    path('project-space/groups/<int:pk>/edit/', AccessGroupUpdateView.as_view(), name='myproject_access_group_update'),
    path('project-space/groups/<int:pk>/delete/', AccessGroupDeleteView.as_view(), name='myproject_access_group_delete'),

    # MyCatalog-scoped Settings
    path('catalog-space/roles/', AccessRoleListView.as_view(), name='mycatalog_access_role_list'),
    path('catalog-space/groups/', AccessGroupListView.as_view(), name='mycatalog_access_group_list'),
    path('catalog-space/groups/create/', AccessGroupCreateView.as_view(), name='mycatalog_access_group_create'),
    path('catalog-space/groups/<int:pk>/', AccessGroupDetailView.as_view(), name='mycatalog_access_group_detail'),
    path('catalog-space/groups/<int:pk>/edit/', AccessGroupUpdateView.as_view(), name='mycatalog_access_group_update'),
    path('catalog-space/groups/<int:pk>/delete/', AccessGroupDeleteView.as_view(), name='mycatalog_access_group_delete')
]
