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
        qs = self._accessible_projects(user)

        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(metadata__name__icontains=q)

        ct_project = ContentType.objects.get_for_model(Project)

        # Count distinct members across all groups bound to this project.
        # .values('group__resource_bindings__object_id') groups by project pk (the OuterRef),
        # giving us one row per project, then Count('user_id', distinct=True) counts unique members.
        collaborator_subquery = Subquery(
            GroupMembership.objects
            .filter(
                group__resource_bindings__content_type=ct_project,
                group__resource_bindings__object_id=OuterRef('pk'),
            )
            .values('group__resource_bindings__object_id')
            .annotate(cnt=Count('user_id', distinct=True))
            .values('cnt')[:1],
            output_field=IntegerField(),
        )

        return qs.annotate(
            collaborator_count=Coalesce(
                collaborator_subquery,
                Value(0),
                output_field=IntegerField(),
            )
        )

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['q'] = self.request.GET.get('q', '')
        # Expose the unsliced, annotated queryset so callers can filter/aggregate further.
        ctx['projects'] = self.get_queryset()
        return ctx

    def _accessible_projects(self, user):
        if user.is_superuser:
            return Project.objects.all()

        ct_project = ContentType.objects.get_for_model(Project)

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
