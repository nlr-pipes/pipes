from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.project.models import Project


def _render_collaborators_partial(request, project, error=None):
    from pipes.project.views.ProjectOverviewView import _collaborators_context
    ctx = _collaborators_context(request, project)
    ctx['project'] = project
    ctx['error'] = error
    return render(request, 'partials/project-collaborators.html', ctx)


class ProjectAccessGroupAddView(LoginRequiredMixin, View):

    def post(self, request, pk):
        project = get_object_or_404(Project, pk=pk)
        if not user_has_role_on_object(request.user, project, min_level=4):
            return HttpResponseForbidden()

        group_id = request.POST.get('group_id')
        group = get_object_or_404(AccessGroup, pk=group_id)
        if not GroupMembership.objects.filter(user=request.user, group=group, role__level__gte=4).exists():
            return HttpResponseForbidden()

        ct = ContentType.objects.get_for_model(Project)
        _, created = GroupResourceBinding.objects.get_or_create(
            group=group, content_type=ct, object_id=project.pk,
        )
        if not created:
            error = f'"{group.name}" already has access to this project.'
            return _render_collaborators_partial(request, project, error=error)

        return _render_collaborators_partial(request, project)
