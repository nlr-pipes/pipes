from django.contrib.auth.decorators import login_required
from django.urls import path

from .views import (
    AccessRoleListView,
    AccessGroupListView,
    AccessGroupCreateView,
    AccessGroupDetailView,
    AccessGroupDeleteView,
    AccessGroupMemberRoleUpdateView,
    UserSearchView,
)
from .views.AccessGroupDetailView import AccessGroupDetailView as _AGDetail


@login_required
def _add_member(request, pk):
    return _AGDetail().post_add_member(request, pk)


@login_required
def _remove_member(request, pk, uid):
    return _AGDetail().post_remove_member(request, pk, uid)


urlpatterns = [
    path('settings/access/roles/', AccessRoleListView.as_view(), name='access_role_list'),
    path('settings/access/groups/', AccessGroupListView.as_view(), name='access_group_list'),
    path('settings/access/groups/create/', AccessGroupCreateView.as_view(), name='access_group_create'),
    path('settings/access/groups/<int:pk>/', AccessGroupDetailView.as_view(), name='access_group_detail'),
    path('settings/access/groups/<int:pk>/members/add/', _add_member, name='access_group_member_add'),
    path('settings/access/groups/<int:pk>/members/<int:uid>/remove/', _remove_member, name='access_group_member_remove'),
    path('settings/access/groups/<int:pk>/members/<int:uid>/role/', AccessGroupMemberRoleUpdateView.as_view(), name='access_group_member_role_update'),
    path('settings/access/groups/<int:pk>/delete/', AccessGroupDeleteView.as_view(), name='access_group_delete'),
    path('settings/access/users/search/', UserSearchView.as_view(), name='access_user_search'),
]
