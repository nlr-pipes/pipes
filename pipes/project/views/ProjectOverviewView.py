from django.shortcuts import render, get_object_or_404
from django.views import View

from pipes.project.models import Project


class ProjectOverviewView(View):
    def get(self, request, *args, **kwargs):
        project_id = request.GET.get('k')

        if not project_id:
            return render(request, 'project-overview.html', {'project': None})

        project = get_object_or_404(Project, pk=project_id)
        return render(request, 'project-overview.html', {'project': project})
