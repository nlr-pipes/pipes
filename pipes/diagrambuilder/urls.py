from django.urls import path

from .views import DiagramCreateView


urlpatterns = [
    path('workspace/diagram/create/', DiagramCreateView.as_view(), name='diagram_create'),
]
