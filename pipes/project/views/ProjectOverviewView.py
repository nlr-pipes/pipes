from django.shortcuts import render
from django.views import View


class ProjectOverviewView(View):
    def get(self, request, *args, **kwargs):
        project_id = request.GET.get('k')

        if not project_id:
            # Handle missing query parameter
            return render(request, 'error.html', {'message': 'Project ID is required'}, status=400)

        try:
            # TODO: Fetch project by ID/code
            # project = Project.objects.get(code=project_id)
            # context = {'project': project}
            context = {'project_id': project_id}
            return render(request, 'project-overview.html', context)
        except Exception as e:
            # TODO: Handle Project.DoesNotExist
            return render(request, 'error.html', {'message': 'Project not found'}, status=404)
