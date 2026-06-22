from django.urls import path

from pipes.family.apis.PipelineLoadAPI import PipelineLoadAPI
from pipes.family.apis.PipelineSaveAPI import PipelineSaveAPI
from pipes.family.apis.PipelineMetadataAPI import PipelineMetadataAPI
from pipes.family.apis.ProjectRunLoadAPI import ProjectRunLoadAPI
from pipes.family.apis.ProjectRunSaveAPI import ProjectRunSaveAPI
from pipes.family.views import (
    SetFamilyView,
    ProjectAccessGroupListView,
    ProjectAccessRoleListView,
    ProjectDeleteView,
    ProjectListView,
    ProjectModelDeleteView,
    ProjectModelDetailView,
    ProjectModelListView,
    ProjectModelRunDeleteView,
    ProjectModelRunDetailView,
    ProjectModelRunListView,
    ProjectOverviewView,
    ProjectPipelineView,
    ProjectRunDetailView,
    ProjectRunListView,
    ProjectTimelineView,
    ProjectMilestoneListView,
    ProjectTeamDetailView,
    ProjectTeamListView,
)


urlpatterns = [
    path("set-family/", SetFamilyView.as_view(), name="set_family"),

    path("api/pipeline/<int:project_pk>/",
         PipelineLoadAPI.as_view(), name="api_pipeline_load"),
    path("api/pipeline/<int:project_pk>/save/",
         PipelineSaveAPI.as_view(), name="api_pipeline_save"),
    path("api/pipeline/metadata/<int:entity_pk>/",
         PipelineMetadataAPI.as_view(), name="api_pipeline_metadata"),

    path("api/projectrun/<int:run_pk>/",
         ProjectRunLoadAPI.as_view(), name="api_projectrun_load"),
    path("api/projectrun/<int:run_pk>/save/",
         ProjectRunSaveAPI.as_view(), name="api_projectrun_save"),

    path("myspace/projects/",
         ProjectListView.as_view(), name="project_list"),
    path("myspace/milestones/",
         ProjectMilestoneListView.as_view(), name="project_milestone_list"),
    path("project/<int:pk>/overview/",
         ProjectOverviewView.as_view(), name="project_overview"),
    path("project/<int:pk>/pipeline/",
         ProjectPipelineView.as_view(), name="entity_pipeline"),
    path("project/<int:pk>/timeline/",
         ProjectTimelineView.as_view(), name="entity_timeline"),
    path("project/<int:pk>/models/",
         ProjectModelListView.as_view(), name="project_model_list"),
    path("project/<int:project_pk>/models/<int:model_pk>/",
         ProjectModelDetailView.as_view(), name="project_model_detail"),
    path("project/<int:project_pk>/models/<int:model_pk>/delete/",
         ProjectModelDeleteView.as_view(), name="project_model_delete"),
    path("project/<int:project_pk>/models/<int:model_pk>/runs/",
         ProjectModelRunListView.as_view(), name="project_model_run_list"),
    path("project/<int:project_pk>/models/<int:model_pk>/runs/<int:run_pk>/",
         ProjectModelRunDetailView.as_view(), name="project_model_run_detail"),
    path("project/<int:project_pk>/models/<int:model_pk>/runs/<int:run_pk>/delete/",
         ProjectModelRunDeleteView.as_view(), name="project_model_run_delete"),
    path("project/<int:pk>/runs/",
         ProjectRunListView.as_view(), name="project_run_list"),
    path("project/<int:project_pk>/runs/<int:run_pk>/",
         ProjectRunDetailView.as_view(), name="project_run_detail"),
    path("project/<int:pk>/teams/",
         ProjectTeamListView.as_view(), name="project_team_list"),
    path("project/<int:project_pk>/teams/<int:team_pk>/",
         ProjectTeamDetailView.as_view(), name="project_team_detail"),
    path("project/<int:pk>/groups/",
         ProjectAccessGroupListView.as_view(), name="project_access_group_list"),
    path("project/<int:pk>/roles/",
         ProjectAccessRoleListView.as_view(), name="project_access_role_list"),
    path("project/<int:pk>/delete/",
         ProjectDeleteView.as_view(), name="project_delete"),
]
