from django.urls import path

from .views import *


urlpatterns = [
    path('access/roles/', AccessRoleListView.as_view(), name='access_role_list')
]
