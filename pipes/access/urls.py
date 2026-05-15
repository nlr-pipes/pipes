from django.urls import path

from .views import AccessRoleListView, UserSearchView


urlpatterns = [
    path('access/roles/', AccessRoleListView.as_view(), name='access_role_list'),
    path('access/users/search/', UserSearchView.as_view(), name='access_user_search'),
]
