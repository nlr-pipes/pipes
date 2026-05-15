from django.urls import path

from .apis import ConfigSubmitAPI, ConfigValidateAPI
from .views import ConfigRecordCreateView, ConfigRecordDeleteView, ConfigRecordListView

apipatterns = [
    path('api/config/validate/', ConfigValidateAPI.as_view(), name='config_validate_api'),
    path('api/config/submit/', ConfigSubmitAPI.as_view(), name='config_submit_api'),
]

urlpatterns = [
    path('workspace/configs/', ConfigRecordListView.as_view(), name='config_record_list'),
    path('workspace/configs/create/', ConfigRecordCreateView.as_view(), name='config_record_create'),
    path('workspace/configs/<int:pk>/delete/', ConfigRecordDeleteView.as_view(), name='config_record_delete'),
] + apipatterns
