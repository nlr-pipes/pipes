from django.urls import path

from .views import *


urlpatterns = [
    path("project/phases/", ProjectPhaseListView.as_view(), name="project_phase_list"),
]
