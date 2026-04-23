from django.urls import path

from .views import *

urlpatterns = [
    path("catalog/datasets/", CatalogDatasetListView.as_view(), name="catalog_dataset_list"),
    path("catalog/dataset/create/", CatalogDatasetCreateView.as_view(), name="catalog_dataset_create"),
]
