from django.http import HttpResponseRedirect
from django.urls import path, reverse
from django.views.generic import RedirectView

from pipes.domain.views import (
    EntityAccessGroupAddView,
    EntityAccessGroupRevokeView,
    EntityAttributeListView,
    EntityListView,
    EntityOverviewView,
    EntityPipelineView,
    EntityTimelineView,
)


def _project_list_redirect(request):
    return HttpResponseRedirect(
        reverse('entity_list', kwargs={'family': 'default', 'kind': 'project'})
    )


def _milestone_list_redirect(request):
    return HttpResponseRedirect(
        reverse('entity_attribute_list', kwargs={'family': 'default', 'kind': 'project', 'attr': 'milestones'})
    )


urlpatterns = [
    path("workspace/entities/<str:family>/<str:kind>/",
         EntityListView.as_view(), name="entity_list"),
    path("workspace/entities/<str:family>/<str:kind>/<str:attr>/",
         EntityAttributeListView.as_view(), name="entity_attribute_list"),
    path("workspace/projects/",
         _project_list_redirect,
         name="project_list"),
    path("workspace/milestones/",
         _milestone_list_redirect,
         name="milestone_list"),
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
