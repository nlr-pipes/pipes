from django.urls import path

from .views import *


urlpatterns = [
    path("project/teams/", ProjectTeamListView.as_view(), name="project_team_list"),
]
