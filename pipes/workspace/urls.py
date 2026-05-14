from django.urls import path

from .views import WorkspaceView, ConfigRecordListView

urlpatterns = [
    path('workspace/', WorkspaceView.as_view(), name='workspace'),
    path('workspace/config/', ConfigRecordListView.as_view(), name='config_list'),
]
