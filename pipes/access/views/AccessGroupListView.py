from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView

from pipes.access.models import AccessGroup, GroupMembership


def _section_from_request(request):
    url_name = request.resolver_match.url_name if request.resolver_match else ''
    if url_name.startswith('myproject_'):
        return 'myproject'
    if url_name.startswith('mycatalog_'):
        return 'mycatalog'
    return ''


def _group_list_url(section):
    from django.urls import reverse
    if section == 'myproject':
        return reverse('myproject_access_group_list')
    if section == 'mycatalog':
        return reverse('mycatalog_access_group_list')
    return reverse('access_group_list')


def _group_detail_url(section, pk):
    from django.urls import reverse
    if section == 'myproject':
        return reverse('myproject_access_group_detail', args=[pk])
    if section == 'mycatalog':
        return reverse('mycatalog_access_group_detail', args=[pk])
    return reverse('access_group_detail', args=[pk])


def _group_create_url(section):
    from django.urls import reverse
    if section == 'myproject':
        return reverse('myproject_access_group_create')
    if section == 'mycatalog':
        return reverse('mycatalog_access_group_create')
    return reverse('access_group_create')


def _group_delete_url(section, pk):
    from django.urls import reverse
    if section == 'myproject':
        return reverse('myproject_access_group_delete', args=[pk])
    if section == 'mycatalog':
        return reverse('mycatalog_access_group_delete', args=[pk])
    return reverse('access_group_delete', args=[pk])


def _group_update_url(section, pk):
    from django.urls import reverse
    if section == 'myproject':
        return reverse('myproject_access_group_update', args=[pk])
    if section == 'mycatalog':
        return reverse('mycatalog_access_group_update', args=[pk])
    return reverse('access_group_update', args=[pk])


class AccessGroupListView(LoginRequiredMixin, ListView):
    model = AccessGroup
    template_name = 'access-group-list.html'
    context_object_name = 'access_groups'

    def get_queryset(self):
        user = self.request.user
        if user.is_superuser:
            qs = AccessGroup.objects.all().order_by('name')
        else:
            qs = AccessGroup.objects.filter(
                memberships__user=user
            ).distinct().order_by('name')
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(name__icontains=q)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['right_sidebar_expanded'] = True
        ctx['q'] = self.request.GET.get('q', '').strip()
        section = _section_from_request(self.request)
        ctx['section'] = section
        ctx['group_create_url'] = _group_create_url(section)
        if section == 'myproject':
            ctx['group_detail_url_name'] = 'myproject_access_group_detail'
        elif section == 'mycatalog':
            ctx['group_detail_url_name'] = 'mycatalog_access_group_detail'
        else:
            ctx['group_detail_url_name'] = 'access_group_detail'
        user = self.request.user
        if user.is_superuser:
            ctx['manageable_group_ids'] = set(
                AccessGroup.objects.values_list('pk', flat=True)
            )
        else:
            ctx['manageable_group_ids'] = set(
                AccessGroup.objects.filter(
                    memberships__user=user,
                    memberships__role__level__gte=5,
                ).values_list('pk', flat=True)
            )

        group_ids = [g.pk for g in ctx['access_groups']]

        # Annotate each group with the requesting user's role
        my_memberships = {
            m.group_id: m.role.name
            for m in GroupMembership.objects
            .filter(group_id__in=group_ids, user=user)
            .select_related('role')
        }

        # Bulk-fetch all members per group — no N+1
        all_memberships_by_group = {}
        for m in GroupMembership.objects.filter(
            group_id__in=group_ids
        ).select_related('user', 'user__profile__organization', 'role').order_by('user__email'):
            all_memberships_by_group.setdefault(m.group_id, []).append(m)

        for group in ctx['access_groups']:
            group.my_role = my_memberships.get(group.pk, '—')
            group.all_members = all_memberships_by_group.get(group.pk, [])

        return ctx
