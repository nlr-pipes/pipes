from django.urls import path

from pipes.domain.views import EntityListView, EntityPipelineView, EntityTimelineView

urlpatterns = [
    path("workspace/entities/<str:family>/<str:kind>/",
         EntityListView.as_view(), name="entity_list"),
    path("entity/<int:pk>/pipeline/",
         EntityPipelineView.as_view(), name="entity_pipeline"),
    path("entity/<int:pk>/timeline/",
         EntityTimelineView.as_view(), name="entity_timeline"),
]
