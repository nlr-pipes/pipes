from django.urls import path

from .apis import ConfigSubmitAPI, ConfigValidateAPI
from .views import (
    ConfigRecordAccessGroupAddView,
    ConfigRecordAccessGroupRevokeView,
    ConfigRecordAccessUserAddView,
    ConfigRecordAccessUserRevokeView,
    ConfigRecordCreateView,
    ConfigRecordDeleteView,
    ConfigRecordListView,
)

apipatterns = [
    path('api/config/validate/', ConfigValidateAPI.as_view(), name='config_validate_api'),
    path('api/config/submit/', ConfigSubmitAPI.as_view(), name='config_submit_api'),
]

urlpatterns = [
    path('workspace/configs/', ConfigRecordListView.as_view(), name='config_record_list'),
    path('workspace/configs/create/', ConfigRecordCreateView.as_view(), name='config_record_create'),
    path('workspace/configs/<int:pk>/delete/', ConfigRecordDeleteView.as_view(), name='config_record_delete'),
    path('workspace/configs/<int:pk>/access/group/add/', ConfigRecordAccessGroupAddView.as_view(), name='config_record_access_group_add'),
    path('workspace/configs/<int:pk>/access/group/<int:gid>/revoke/', ConfigRecordAccessGroupRevokeView.as_view(), name='config_record_access_group_revoke'),
    path('workspace/configs/<int:pk>/access/user/add/', ConfigRecordAccessUserAddView.as_view(), name='config_record_access_user_add'),
    path('workspace/configs/<int:pk>/access/user/<int:uid>/revoke/', ConfigRecordAccessUserRevokeView.as_view(), name='config_record_access_user_revoke'),
] + apipatterns
