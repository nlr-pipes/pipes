from django.urls import path, reverse_lazy
from django.views.generic import RedirectView

from pipes.domain.views.EntityAccessGroupAddView import EntityAccessGroupAddView
from pipes.domain.views.EntityAccessGroupRevokeView import EntityAccessGroupRevokeView
from pipes.family.views import (
    EntityAttributeListView,
    EntityListView,
    EntityOverviewView,
    EntityPipelineView,
    EntityTimelineView,
)


urlpatterns = [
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
    path("entity/<int:pk>/access/group/add/",
         EntityAccessGroupAddView.as_view(), name="entity_access_group_add"),
    path("entity/<int:pk>/access/group/<int:gid>/revoke/",
         EntityAccessGroupRevokeView.as_view(), name="entity_access_group_revoke"),
    path("myspace/projects/",
         RedirectView.as_view(
             url=reverse_lazy('entity_list', kwargs={'family': 'default', 'kind': 'project'}),
             permanent=False,
         ),
         name="project_list"),
    path("myspace/milestones/",
         RedirectView.as_view(
             url=reverse_lazy('entity_attribute_list', kwargs={'family': 'default', 'kind': 'project', 'attr': 'milestones'}),
             permanent=False,
         ),
         name="milestone_list"),
]
