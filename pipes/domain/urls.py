from django.urls import path

from pipes.domain.views import EntityPipelineView, EntityTimelineView

urlpatterns = [
    path("entity/<int:pk>/pipeline/",
         EntityPipelineView.as_view(), name="entity_pipeline"),
    path("entity/<int:pk>/timeline/",
         EntityTimelineView.as_view(), name="entity_timeline"),
]
