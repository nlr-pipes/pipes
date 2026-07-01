from django.urls import path

from .views import (
    CatalogView,
    CatalogListView,
    CatalogCreateView,
    CatalogDetailView,
    CatalogUpdateView,
    CatalogAccessGroupAddView,
    CatalogAccessGroupRevokeView,
    CatalogModelListView,
    CatalogModelDetailView,
    CatalogModelDeleteView,
    CatalogDatasetListView,
    CatalogDatasetDetailView,
    CatalogDatasetDeleteView,
)

urlpatterns = [
    path('catalog/', CatalogView.as_view(), name='catalog'),
    path('catalogs/', CatalogListView.as_view(), name='catalog_list'),
    path('catalogs/create/', CatalogCreateView.as_view(), name='catalog_create'),
    path('catalogs/<int:pk>/', CatalogDetailView.as_view(), name='catalog_detail'),
    path('catalogs/<int:pk>/update/', CatalogUpdateView.as_view(), name='catalog_update'),
    path('catalogs/<int:pk>/access/add/', CatalogAccessGroupAddView.as_view(), name='catalog_access_group_add'),
    path('catalogs/<int:pk>/access/<int:gid>/revoke/', CatalogAccessGroupRevokeView.as_view(), name='catalog_access_group_revoke'),
    path('catalog/models/', CatalogModelListView.as_view(), name='catalog_model_list'),
    path('catalog/models/<int:pk>/', CatalogModelDetailView.as_view(), name='catalog_model_detail'),
    path('catalog/models/<int:pk>/delete/', CatalogModelDeleteView.as_view(), name='catalog_model_delete'),
    path('catalog/datasets/', CatalogDatasetListView.as_view(), name='catalog_dataset_list'),
    path('catalog/datasets/<int:pk>/', CatalogDatasetDetailView.as_view(), name='catalog_dataset_detail'),
    path('catalog/datasets/<int:pk>/delete/', CatalogDatasetDeleteView.as_view(), name='catalog_dataset_delete'),
]
