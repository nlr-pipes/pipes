from django.urls import path

from .views import *


urlpatterns = [
    path("project/modelruns/", ProjectModelRunListView.as_view(), name="project_modelrun_list"),
]
