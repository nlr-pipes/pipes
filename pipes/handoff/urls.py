from django.urls import path

from .views import ProjectHandoffListView


urlpatterns = [
    path("project/handoffs/", ProjectHandoffListView.as_view(), name="project_handoff_list"),
]
