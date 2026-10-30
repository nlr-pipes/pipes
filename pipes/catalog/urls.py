from django.urls import path

from .apis import CatalogItemListAPI, CatalogItemDetailAPI, CatalogListAPI, CatalogDetailAPI, CatalogItemsAPI, CatalogGroupsAPI
from .views import (
    CatalogView,
    CatalogListView,
    CatalogCreateView,
    CatalogDetailView,
    CatalogUpdateView,
    CatalogAccessGroupAddView,
    CatalogAccessGroupRevokeView,
    CatalogGroupAccessGroupAddView,
    CatalogGroupAccessGroupRevokeView,
    CatalogDeleteView,
    CatalogModelListView,
    CatalogModelDetailView,
    CatalogModelDeleteView,
    CatalogDatasetListView,
    CatalogDatasetDetailView,
    CatalogDatasetDeleteView,
    CatalogBrowseView,
    CatalogItemEditView,
    CatalogCommentAddView,
    CatalogCommentDeleteView,
    CatalogCommentEditView,
    CatalogCuratorAddView,
    CatalogCuratorRemoveView,
    CatalogItemCurateView,
    CatalogCurationView,
)

urlpatterns = [
    # API endpoints
    path('api/catalog/items/', CatalogItemListAPI.as_view(), name='api_catalog_item_list'),
    path('api/catalog/items/<int:pk>/', CatalogItemDetailAPI.as_view(), name='api_catalog_item_detail'),
    path('api/catalogs/', CatalogListAPI.as_view(), name='api_catalog_list'),
    path('api/catalogs/<int:pk>/', CatalogDetailAPI.as_view(), name='api_catalog_detail'),
    path('api/catalogs/<int:pk>/items/', CatalogItemsAPI.as_view(), name='api_catalog_items'),

    # NOTE: Re-enable this endpoint when we have a use case for it.
    # path('api/catalogs/<int:pk>/groups/', CatalogGroupsAPI.as_view(), name='api_catalog_groups'),

    # Web views
    path('catalog/', CatalogView.as_view(), name='catalog'),
    path('catalogs/', CatalogListView.as_view(), name='catalog_list'),
    path('catalogs/create/', CatalogCreateView.as_view(), name='catalog_create'),
    path('catalogs/<int:pk>/', CatalogDetailView.as_view(), name='catalog_detail'),
    path('catalogs/<int:pk>/browse/', CatalogBrowseView.as_view(), name='catalog_browse'),
    path('catalogs/<int:pk>/update/', CatalogUpdateView.as_view(), name='catalog_update'),
    path('catalogs/<int:pk>/delete/', CatalogDeleteView.as_view(), name='catalog_delete'),
    path('catalogs/<int:pk>/access/add/', CatalogAccessGroupAddView.as_view(), name='catalog_access_group_add'),
    path('catalogs/<int:pk>/access/<int:gid>/revoke/', CatalogAccessGroupRevokeView.as_view(), name='catalog_access_group_revoke'),
    path('catalogs/<int:pk>/groups/<int:cgid>/access/add/', CatalogGroupAccessGroupAddView.as_view(), name='catalog_group_access_group_add'),
    path('catalogs/<int:pk>/groups/<int:cgid>/access/<int:gid>/revoke/', CatalogGroupAccessGroupRevokeView.as_view(), name='catalog_group_access_group_revoke'),
    path('catalog/models/', CatalogModelListView.as_view(), name='catalog_model_list'),
    path('catalog/models/<int:pk>/', CatalogModelDetailView.as_view(), name='catalog_model_detail'),
    path('catalog/models/<int:pk>/edit/', CatalogItemEditView.as_view(), {'kind': 'catalog_model'}, name='catalog_model_edit'),
    path('catalog/models/<int:pk>/delete/', CatalogModelDeleteView.as_view(), name='catalog_model_delete'),
    path('catalog/datasets/', CatalogDatasetListView.as_view(), name='catalog_dataset_list'),
    path('catalog/datasets/<int:pk>/', CatalogDatasetDetailView.as_view(), name='catalog_dataset_detail'),
    path('catalog/datasets/<int:pk>/edit/', CatalogItemEditView.as_view(), {'kind': 'catalog_dataset'}, name='catalog_dataset_edit'),
    path('catalog/datasets/<int:pk>/delete/', CatalogDatasetDeleteView.as_view(), name='catalog_dataset_delete'),
    path('catalogs/<int:pk>/comments/add/', CatalogCommentAddView.as_view(), name='catalog_comment_add'),
    path('catalogs/comments/<int:comment_pk>/delete/', CatalogCommentDeleteView.as_view(), name='catalog_comment_delete'),
    path('catalogs/comments/<int:comment_pk>/edit/', CatalogCommentEditView.as_view(), name='catalog_comment_edit'),

    # Curation (ADR 0020)
    path('catalogs/<int:pk>/curation/', CatalogCurationView.as_view(), name='catalog_curation'),
    path('catalogs/<int:pk>/curators/add/', CatalogCuratorAddView.as_view(), name='catalog_curator_add'),
    path('catalogs/<int:pk>/curators/<int:uid>/remove/', CatalogCuratorRemoveView.as_view(), name='catalog_curator_remove'),
    path('catalogs/<int:catalog_pk>/items/<int:pk>/curate/', CatalogItemCurateView.as_view(), name='catalog_item_curate'),
]
