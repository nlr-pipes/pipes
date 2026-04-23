from django.urls import path

from .views import CatalogProjectListView


urlpatterns = [
    path('catalog/projects/', CatalogProjectListView.as_view(), name='catalog_project_list'),
]
