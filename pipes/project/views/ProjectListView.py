from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Count, IntegerField, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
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
            qs = qs.filter(metadata__name__icontains=q)

        return qs.annotate(
            collaborator_count=Coalesce(
                Subquery(
                    GroupMembership.objects
                    .filter(
                        group__resource_bindings__content_type=ct_project,
                        group__resource_bindings__object_id=OuterRef('pk'),
                    )
                    .order_by()
                    .values('group__resource_bindings__object_id')
                    .annotate(cnt=Count('user_id', distinct=True))
                    .values('cnt')[:1],
                    output_field=IntegerField(),
                ),
                Value(0),
                output_field=IntegerField(),
            )
        )

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['q'] = self.request.GET.get('q', '')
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
