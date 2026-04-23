from django.urls import path

from .views import CatalogModelListView, CatalogModelCreateView


urlpatterns = [
    path("catalog/models/", CatalogModelListView.as_view(), name="catalog_model_list"),
    path("catalog/model/create/", CatalogModelCreateView.as_view(), name="catalog_model_create"),
]
