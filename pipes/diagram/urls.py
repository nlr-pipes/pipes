from django.urls import path

from .views import DiagramRecordCreateView, DiagramRecordListView


urlpatterns = [
    path('myproject/diagrams/', DiagramRecordListView.as_view(), name='diagram_record_list'),
    path('myproject/diagrams/create/', DiagramRecordCreateView.as_view(), name='diagram_record_create'),
]
