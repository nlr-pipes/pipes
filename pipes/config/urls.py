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
    # MyProject-scoped Config Records
    path('project/configs/', ConfigRecordListView.as_view(), name='myproject_config_record_list'),
    path('project/configs/create/', ConfigRecordCreateView.as_view(), name='myproject_config_record_create'),
    path('project/configs/<int:pk>/', ConfigRecordUpdateView.as_view(), name='myproject_config_record_update'),
    path('project/configs/<int:pk>/delete/', ConfigRecordDeleteView.as_view(), name='myproject_config_record_delete'),

    # MyCatalog-scoped Config Records for Models
    path('catalog/models/configs/create/', ConfigRecordCreateView.as_view(), name='mycatalog_model_config_record_create'),
    path('catalog/models/configs/<int:pk>/', ConfigRecordUpdateView.as_view(), name='mycatalog_model_config_record_update'),
    path('catalog/models/configs/<int:pk>/delete/', ConfigRecordDeleteView.as_view(), name='mycatalog_model_config_record_delete'),
    path('catalog/datasets/configs/create/', ConfigRecordCreateView.as_view(), name='mycatalog_dataset_config_record_create'),
    path('catalog/datasets/configs/<int:pk>/', ConfigRecordUpdateView.as_view(), name='mycatalog_dataset_config_record_update'),
    path('catalog/datasets/configs/<int:pk>/delete/', ConfigRecordDeleteView.as_view(), name='mycatalog_dataset_config_record_delete'),

    # Section-agnostic Config Record sub-routes (access and comments)
    path('configs/<int:pk>/access/group/add/', ConfigRecordAccessGroupAddView.as_view(), name='config_record_access_group_add'),
    path('configs/<int:pk>/access/group/<int:gid>/revoke/', ConfigRecordAccessGroupRevokeView.as_view(), name='config_record_access_group_revoke'),
    path('configs/<int:pk>/comments/add/', ConfigCommentAddView.as_view(), name='config_comment_add'),
    path('configs/comments/<int:comment_pk>/delete/', ConfigCommentDeleteView.as_view(), name='config_comment_delete'),
    path('configs/comments/<int:comment_pk>/edit/', ConfigCommentEditView.as_view(), name='config_comment_edit'),
] + apipatterns
