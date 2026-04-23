from django.urls import path

from .views import *


urlpatterns = [
    path('project/access-roles/', ProjectAccessRoleListView.as_view(), name='project_access_role_list')
]
