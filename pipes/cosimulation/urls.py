
from django.urls import path

from .views import *


urlpatterns = [
    path('project/cosimulations/', ProjectCoSimulationListView.as_view(), name='project_cosimulation_list'),
]

