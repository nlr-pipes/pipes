from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView

from pipes.access.models import AccessGroup


def _section_from_request(request):
    url_name = request.resolver_match.url_name if request.resolver_match else ''
    if url_name.startswith('myspace_'):
        return 'myspace'
    if url_name.startswith('catalog_'):
        return 'catalog'
    return ''


def _group_list_url(section):
    from django.urls import reverse
    if section == 'myspace':
        return reverse('myspace_access_group_list')
    if section == 'catalog':
        return reverse('catalog_access_group_list')
    return reverse('access_group_list')


def _group_detail_url(section, pk):
    from django.urls import reverse
    if section == 'myspace':
        return reverse('myspace_access_group_detail', args=[pk])
    if section == 'catalog':
        return reverse('catalog_access_group_detail', args=[pk])
    return reverse('access_group_detail', args=[pk])


def _group_create_url(section):
    from django.urls import reverse
    if section == 'myspace':
        return reverse('myspace_access_group_create')
    if section == 'catalog':
        return reverse('catalog_access_group_create')
    return reverse('access_group_create')


def _group_delete_url(section, pk):
    from django.urls import reverse
    if section == 'myspace':
        return reverse('myspace_access_group_delete', args=[pk])
    if section == 'catalog':
        return reverse('catalog_access_group_delete', args=[pk])
    return reverse('access_group_delete', args=[pk])


class AccessGroupListView(LoginRequiredMixin, ListView):
    model = AccessGroup
    template_name = 'access-group-list.html'
    context_object_name = 'access_groups'

    def get_queryset(self):
        user = self.request.user
        return AccessGroup.objects.filter(
            memberships__user=user
        ).distinct().order_by('name')

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['right_sidebar_expanded'] = True
        section = _section_from_request(self.request)
        ctx['section'] = section
        ctx['group_create_url'] = _group_create_url(section)
        if section == 'myspace':
            ctx['group_detail_url_name'] = 'myspace_access_group_detail'
        elif section == 'catalog':
            ctx['group_detail_url_name'] = 'catalog_access_group_detail'
        else:
            ctx['group_detail_url_name'] = 'access_group_detail'
        user = self.request.user
        ctx['manageable_group_ids'] = set(
            AccessGroup.objects.filter(
                memberships__user=user,
                memberships__role__level__gte=4,
            ).values_list('pk', flat=True)
        )
        return ctx
