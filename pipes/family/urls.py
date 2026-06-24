from django.urls import path

from pipes.family.views import SetFamilyView

urlpatterns = [
    path("set-family/", SetFamilyView.as_view(), name="set_family"),
]
