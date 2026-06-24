from django.urls import path

from .views import CatalogView, CatalogModelListView, CatalogModelDetailView

urlpatterns = [
    path('catalog/', CatalogView.as_view(), name='catalog'),
    path('catalog/models/', CatalogModelListView.as_view(), name='catalog_model_list'),
    path('catalog/models/<int:pk>/', CatalogModelDetailView.as_view(), name='catalog_model_detail'),
]
