from django.urls import path

from pipes.domain.views import (
    EntityAccessGroupAddView,
    EntityAccessGroupRevokeView,
    EntityListView,
    EntityOverviewView,
    EntityPipelineView,
    EntityTimelineView,
)

urlpatterns = [
    path("workspace/entities/<str:family>/<str:kind>/",
         EntityListView.as_view(), name="entity_list"),
    path("entity/<int:pk>/overview/",
         EntityOverviewView.as_view(), name="entity_overview"),
    path("entity/<int:pk>/pipeline/",
         EntityPipelineView.as_view(), name="entity_pipeline"),
    path("entity/<int:pk>/timeline/",
         EntityTimelineView.as_view(), name="entity_timeline"),
    path("entity/<int:pk>/access/group/add/",
         EntityAccessGroupAddView.as_view(), name="entity_access_group_add"),
    path("entity/<int:pk>/access/group/<int:gid>/revoke/",
         EntityAccessGroupRevokeView.as_view(), name="entity_access_group_revoke"),
]
