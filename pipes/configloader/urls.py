from django.urls import path

from .apis import ConfigSubmitAPI, ConfigValidateAPI
from .views import (
    ConfigRecordAccessGroupAddView,
    ConfigRecordAccessGroupRevokeView,
    ConfigRecordCreateView,
    ConfigRecordDeleteView,
    ConfigRecordListView,
)

apipatterns = [
    path('api/config/validate/', ConfigValidateAPI.as_view(), name='config_validate_api'),
    path('api/config/submit/', ConfigSubmitAPI.as_view(), name='config_submit_api'),
]

urlpatterns = [
    path('configs/', ConfigRecordListView.as_view(), name='config_record_list'),
    path('configs/create/', ConfigRecordCreateView.as_view(), name='config_record_create'),
    path('configs/<int:pk>/delete/', ConfigRecordDeleteView.as_view(), name='config_record_delete'),
    path('configs/<int:pk>/access/group/add/', ConfigRecordAccessGroupAddView.as_view(), name='config_record_access_group_add'),
    path('configs/<int:pk>/access/group/<int:gid>/revoke/', ConfigRecordAccessGroupRevokeView.as_view(), name='config_record_access_group_revoke'),
] + apipatterns
