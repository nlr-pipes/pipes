from django.urls import path

from .views import DiagramRecordCreateView, DiagramRecordListView


urlpatterns = [
    path('project-space/diagrams/', DiagramRecordListView.as_view(), name='diagram_record_list'),
    path('project-space/diagrams/create/', DiagramRecordCreateView.as_view(), name='diagram_record_create'),
]
