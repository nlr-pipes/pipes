from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Count, Q
from django.views.generic import ListView

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.project.models import Project


class ProjectListView(LoginRequiredMixin, ListView):
    model = Project
    template_name = 'project-list.html'
    context_object_name = 'projects'
    paginate_by = 50

    def get_queryset(self):
        user = self.request.user
        ct_project = ContentType.objects.get_for_model(Project)
        qs = self._accessible_projects(user, ct_project)

        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(metadata__name__icontains=q)
                | Q(metadata__title__icontains=q)
                | Q(metadata__owner__first_name__icontains=q)
                | Q(metadata__owner__last_name__icontains=q)
            )

        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['q'] = self.request.GET.get('q', '')

        projects = ctx['projects']
        ct_project = ContentType.objects.get_for_model(Project)
        project_pks = [p.pk for p in projects]

        bindings = GroupResourceBinding.objects.filter(
            content_type=ct_project,
            object_id__in=project_pks,
        ).select_related('group')

        groups_by_project = {}
        for b in bindings:
            groups_by_project.setdefault(b.object_id, []).append(b.group)

        for project in projects:
            project.access_groups = groups_by_project.get(project.pk, [])
            groups = groups_by_project.get(project.pk, [])
            if groups:
                group_pks = [g.pk for g in groups]
                project.collaborator_count = (
                    GroupMembership.objects
                    .filter(group__pk__in=group_pks)
                    .values('user')
                    .distinct()
                    .count()
                )
            else:
                project.collaborator_count = 0

        return ctx

    def _accessible_projects(self, user, ct_project):
        if user.is_superuser:
            return Project.objects.all()

        direct_ids = UserResourceBinding.objects.filter(
            user=user,
            content_type=ct_project,
        ).values_list('object_id', flat=True)

        group_ids = GroupResourceBinding.objects.filter(
            content_type=ct_project,
            group__memberships__user=user,
        ).values_list('object_id', flat=True)

        return Project.objects.filter(
            Q(pk__in=direct_ids) | Q(pk__in=group_ids)
        ).distinct()
