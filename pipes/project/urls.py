from django.urls import path

from .views import *


urlpatterns = [
    # Workspace-related URLs
    path("workspace/projects/", ProjectListView.as_view(), name="project_list"),
    path("workspace/milestones/", MilestoneListView.as_view(), name="milestone_list"),

    # Project-related URLs
    path("project/<int:pk>/overview/", ProjectOverviewView.as_view(), name="project_overview"),
    path("project/pipeline/", ProjectPipelineView.as_view(), name="project_pipeline"),
    path("project/timeline/", ProjectTimelineView.as_view(), name="project_timeline"),

    # Project access group management
    path("project/<int:pk>/access/group/add/", ProjectAccessGroupAddView.as_view(), name="project_access_group_add"),
    path("project/<int:pk>/access/group/<int:gid>/revoke/", ProjectAccessGroupRevokeView.as_view(), name="project_access_group_revoke"),
]
