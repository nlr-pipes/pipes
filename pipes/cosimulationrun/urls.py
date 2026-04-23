
from django.urls import path

from .views import *


urlpatterns = [
    path('project/cosimulationruns/', ProjectCoSimulationRunListView.as_view(), name='project_cosimulationrun_list'),
]
