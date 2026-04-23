from django.urls import path

from .views import CatalogsView

urlpatterns = [
    path('catalog/', CatalogsView.as_view(), name='catalog'),
]
