from django.urls import path

from .views import MyspaceView

urlpatterns = [
    path('myspace/', MyspaceView.as_view(), name='myspace'),
]
