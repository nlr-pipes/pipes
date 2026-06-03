from django.urls import path

from .views import DiagramRecordCreateView, DiagramRecordListView


urlpatterns = [
    path('workspace/diagrams/', DiagramRecordListView.as_view(), name='diagram_record_list'),
    path('workspace/diagrams/create/', DiagramRecordCreateView.as_view(), name='diagram_record_create'),
]
