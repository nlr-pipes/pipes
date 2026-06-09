from django.urls import path

from pipes.family.views import (
    EntityAttributeListView,
    EntityListView,
    EntityOverviewView,
    EntityPipelineView,
    EntityTimelineView,
    MilestoneListView,
)


urlpatterns = [
    path("myspace/projects/",
         EntityListView.as_view(), name="project_list",
         kwargs={'family': 'default', 'kind': 'project'}),
    path("myspace/milestones/",
         MilestoneListView.as_view(), name="milestone_list"),
    path("myspace/entities/<str:family>/<str:kind>/",
         EntityListView.as_view(), name="entity_list"),
    path("myspace/entities/<str:family>/<str:kind>/<str:attr>/",
         EntityAttributeListView.as_view(), name="entity_attribute_list"),
    path("entity/<int:pk>/overview/",
         EntityOverviewView.as_view(), name="entity_overview"),
    path("entity/<int:pk>/pipeline/",
         EntityPipelineView.as_view(), name="entity_pipeline"),
    path("entity/<int:pk>/timeline/",
         EntityTimelineView.as_view(), name="entity_timeline"),
]
