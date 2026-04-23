from django.urls import path

from .views import *


urlpatterns = [
    path("project/tasks/", ProjectTaskListView.as_view(), name="project_task_list"),
]
