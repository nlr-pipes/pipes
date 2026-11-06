from django.contrib.auth.decorators import login_required
from django.urls import path

from .views import (
    AccessRoleListView,
    AccessGroupListView,
    AccessGroupCreateView,
    AccessGroupDetailView,
    AccessGroupUpdateView,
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
    # Standalone Access management (reached via the collaborators panel's
    # "Manage your groups" fallback link; no dedicated top-nav entry point
    # since the left sidebar took over navigation)
    path('access/roles/', AccessRoleListView.as_view(), name='access_role_list'),
    path('access/groups/', AccessGroupListView.as_view(), name='access_group_list'),
    path('access/groups/create/', AccessGroupCreateView.as_view(), name='access_group_create'),
    path('access/groups/<int:pk>/', AccessGroupDetailView.as_view(), name='access_group_detail'),
    path('access/groups/<int:pk>/edit/', AccessGroupUpdateView.as_view(), name='access_group_update'),
    path('access/groups/<int:pk>/delete/', AccessGroupDeleteView.as_view(), name='access_group_delete'),

    # MyProject-scoped Settings
    path('myproject/roles/', AccessRoleListView.as_view(), name='myproject_access_role_list'),
    path('myproject/groups/', AccessGroupListView.as_view(), name='myproject_access_group_list'),
    path('myproject/groups/create/', AccessGroupCreateView.as_view(), name='myproject_access_group_create'),
    path('myproject/groups/<int:pk>/', AccessGroupDetailView.as_view(), name='myproject_access_group_detail'),
    path('myproject/groups/<int:pk>/edit/', AccessGroupUpdateView.as_view(), name='myproject_access_group_update'),
    path('myproject/groups/<int:pk>/delete/', AccessGroupDeleteView.as_view(), name='myproject_access_group_delete'),

    # MyCatalog-scoped Settings
    path('mycatalog/roles/', AccessRoleListView.as_view(), name='mycatalog_access_role_list'),
    path('mycatalog/groups/', AccessGroupListView.as_view(), name='mycatalog_access_group_list'),
    path('mycatalog/groups/create/', AccessGroupCreateView.as_view(), name='mycatalog_access_group_create'),
    path('mycatalog/groups/<int:pk>/', AccessGroupDetailView.as_view(), name='mycatalog_access_group_detail'),
    path('mycatalog/groups/<int:pk>/edit/', AccessGroupUpdateView.as_view(), name='mycatalog_access_group_update'),
    path('mycatalog/groups/<int:pk>/delete/', AccessGroupDeleteView.as_view(), name='mycatalog_access_group_delete'),

    # Section-agnostic sub-routes (HTMX member management — no section context needed)
    path('access/groups/<int:pk>/members/add/', _add_member, name='access_group_member_add'),
    path('access/groups/<int:pk>/members/<int:uid>/remove/', _remove_member, name='access_group_member_remove'),
    path('access/groups/<int:pk>/members/<int:uid>/role/', AccessGroupMemberRoleUpdateView.as_view(), name='access_group_member_role_update'),
    path('access/users/search/', UserSearchView.as_view(), name='access_user_search'),
]
