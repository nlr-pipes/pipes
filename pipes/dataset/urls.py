from django.urls import path

from .views import *


urlpatterns = [
    path("project/datasets/", ProjectDatasetListView.as_view(), name="project_dataset_list"),
]
