from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.models import AccessGroup, GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.intake.models import IntakeRecord
from pipes.project.models import Project


def _collaborators_context(request, project):
    ct = ContentType.objects.get_for_model(Project)

    group_bindings = list(GroupResourceBinding.objects.filter(
        content_type=ct, object_id=project.pk
    ).select_related('group'))

    collaborator_rows = []
    seen = set()

    for ub in UserResourceBinding.objects.filter(
        content_type=ct, object_id=project.pk
    ).select_related('user', 'role'):
        key = (ub.user_id, None)
        if key not in seen:
            seen.add(key)
            collaborator_rows.append({'user': ub.user, 'role': ub.role, 'group': None})

    bound_group_ids = [gb.group_id for gb in group_bindings]
    memberships_by_group = {}
    for m in GroupMembership.objects.filter(
        group_id__in=bound_group_ids
    ).select_related('user', 'role', 'group'):
        memberships_by_group.setdefault(m.group_id, []).append(m)

    for gb in group_bindings:
        for m in memberships_by_group.get(gb.group_id, []):
            key = (m.user_id, gb.group_id)
            if key not in seen:
                seen.add(key)
                collaborator_rows.append({'user': m.user, 'role': m.role, 'group': gb.group})

    collaborator_rows.sort(key=lambda r: (r['user'].email, r['group'].name if r['group'] else ''))

    return {
        'group_bindings': group_bindings,
        'collaborator_rows': collaborator_rows,
        'user_groups': AccessGroup.objects.filter(memberships__user=request.user).distinct(),
        'is_admin': user_has_role_on_object(request.user, project, min_level=4),
        'creator': project.created_by,
    }


def _intake_context(project):
    project_ct = ContentType.objects.get_for_model(Project)
    try:
        intake = IntakeRecord.objects.select_related('source_content_type').get(
            target_content_type=project_ct,
            target_object_id=project.pk,
        )
    except IntakeRecord.DoesNotExist:
        return {'intake_config_record': None, 'intake_diagram_record': None}

    from pipes.configloader.models import ConfigRecord
    from pipes.diagrambuilder.models import DiagramRecord

    config_record = None
    diagram_record = None
    source_model = intake.source_content_type.model_class()
    if source_model is ConfigRecord:
        try:
            config_record = ConfigRecord.objects.get(pk=intake.source_object_id)
        except ConfigRecord.DoesNotExist:
            pass
    elif source_model is DiagramRecord:
        try:
            diagram_record = DiagramRecord.objects.get(pk=intake.source_object_id)
        except DiagramRecord.DoesNotExist:
            pass

    return {'intake_config_record': config_record, 'intake_diagram_record': diagram_record}


class ProjectOverviewView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        project = get_object_or_404(Project, pk=kwargs['pk'])
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=1):
            raise PermissionDenied
        ctx = {'project': project}
        ctx.update(_collaborators_context(request, project))
        ctx.update(_intake_context(project))
        return render(request, 'project-overview.html', ctx)
