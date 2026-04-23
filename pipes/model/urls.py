from django.urls import path

from .views import ProjectModelListView


urlpatterns = [
    path("project/models/", ProjectModelListView.as_view(), name="project_model_list"),
]
