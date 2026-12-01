from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.domain.helpers.team_rules import team_has_members
from pipes.domain.models import Entity, EntityRelationship
from pipes.domain.utils import downstream
from pipes.family.utils import get_kind_label

MEMBERS_BLOCK_MESSAGE = 'Remove all members before deleting the team attached to the project.'


class ProjectTeamDeleteView(LoginRequiredMixin, View):
    """Delete one team. Only the team's own relationships and the team entity go;
    the models it is affiliated with are left alone (so downstream() is not used
    to choose what to delete)."""

    http_method_names = ['post', 'options']

    def post(self, request, *args, **kwargs):
        project = get_object_or_404(Entity, pk=kwargs['project_pk'], kind='project')
        if not request.user.is_superuser and not user_has_role_on_object(request.user, project, min_level=5):
            raise PermissionDenied

        team = get_object_or_404(
            downstream(project).filter(kind='team'),
            pk=kwargs['team_pk'],
        )
        meta = team.current_version.metadata if team.current_version else {}

        if team_has_members(meta):
            messages.error(request, MEMBERS_BLOCK_MESSAGE, extra_tags='danger')
            return redirect(reverse('project_team_detail', args=[project.pk, team.pk]))

        label = get_kind_label(team.family, team.kind)
        name = meta.get('name') or team.name

        with transaction.atomic():
            EntityRelationship.objects.filter(Q(source=team) | Q(target=team)).delete()
            team.delete()

        messages.success(request, f'{label} "{name}" deleted.')
        return redirect(reverse('project_team_list', args=[project.pk]))
