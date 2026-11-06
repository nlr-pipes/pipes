from django.urls import path

from .apis import ConfigSubmitAPI, ConfigValidateAPI
from .views import (
    ConfigRecordAccessGroupAddView,
    ConfigRecordAccessGroupRevokeView,
    ConfigRecordCreateView,
    ConfigRecordDeleteView,
    ConfigRecordListView,
    ConfigRecordUpdateView,
    ConfigCommentAddView,
    ConfigCommentDeleteView,
    ConfigCommentEditView,
)

apipatterns = [
    path('api/config/validate/', ConfigValidateAPI.as_view(), name='config_validate_api'),
    path('api/config/submit/', ConfigSubmitAPI.as_view(), name='config_submit_api'),
]

urlpatterns = [
    path('myproject/configs/', ConfigRecordListView.as_view(), name='myproject_config_record_list'),
    path('myproject/configs/create/', ConfigRecordCreateView.as_view(), name='myproject_config_record_create'),
    path('myproject/configs/<int:pk>/', ConfigRecordUpdateView.as_view(), name='myproject_config_record_update'),
    path('myproject/configs/<int:pk>/delete/', ConfigRecordDeleteView.as_view(), name='myproject_config_record_delete'),
    path('mycatalog/models/configs/create/', ConfigRecordCreateView.as_view(), name='mycatalog_model_config_record_create'),
    path('mycatalog/models/configs/<int:pk>/', ConfigRecordUpdateView.as_view(), name='mycatalog_model_config_record_update'),
    path('mycatalog/models/configs/<int:pk>/delete/', ConfigRecordDeleteView.as_view(), name='mycatalog_model_config_record_delete'),
    path('mycatalog/datasets/configs/create/', ConfigRecordCreateView.as_view(), name='mycatalog_dataset_config_record_create'),
    path('mycatalog/datasets/configs/<int:pk>/', ConfigRecordUpdateView.as_view(), name='mycatalog_dataset_config_record_update'),
    path('mycatalog/datasets/configs/<int:pk>/delete/', ConfigRecordDeleteView.as_view(), name='mycatalog_dataset_config_record_delete'),
    path('configs/<int:pk>/access/group/add/', ConfigRecordAccessGroupAddView.as_view(), name='config_record_access_group_add'),
    path('configs/<int:pk>/access/group/<int:gid>/revoke/', ConfigRecordAccessGroupRevokeView.as_view(), name='config_record_access_group_revoke'),
    path('configs/<int:pk>/comments/add/', ConfigCommentAddView.as_view(), name='config_comment_add'),
    path('configs/comments/<int:comment_pk>/delete/', ConfigCommentDeleteView.as_view(), name='config_comment_delete'),
    path('configs/comments/<int:comment_pk>/edit/', ConfigCommentEditView.as_view(), name='config_comment_edit'),
] + apipatterns
