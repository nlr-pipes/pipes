from django.urls import path

from pipes.domain.apis.EntityFieldsAPI import EntityFieldsAPI
from pipes.domain.views.EntityAccessGroupAddView import EntityAccessGroupAddView
from pipes.domain.views.EntityAccessGroupRevokeView import EntityAccessGroupRevokeView

urlpatterns = [
    path("api/entity/<int:pk>/fields/",
         EntityFieldsAPI.as_view(), name="api_entity_fields"),
    path("entity/<int:pk>/access/group/add/",
         EntityAccessGroupAddView.as_view(), name="entity_access_group_add"),
    path("entity/<int:pk>/access/group/<int:gid>/revoke/",
         EntityAccessGroupRevokeView.as_view(), name="entity_access_group_revoke"),
]
