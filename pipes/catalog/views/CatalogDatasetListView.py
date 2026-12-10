from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.views.generic import TemplateView

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.catalog.helpers.config_intake import extract_model_names
from pipes.catalog.helpers.list_entries import (
    build_list_entries, paginate, parse_sort, sort_links,
)
from pipes.config.models import ConfigRecord


def _configs_in_flight(user, context_kind):
    ct_config = ContentType.objects.get_for_model(ConfigRecord)
    base = ConfigRecord.objects.filter(
        context_kind=context_kind,
        status__in=[ConfigRecord.Status.DRAFT, ConfigRecord.Status.VALIDATED],
    )
    if not user.is_superuser:
        urb_ids = UserResourceBinding.objects.filter(
            user=user, content_type=ct_config,
        ).values_list('object_id', flat=True)
        user_group_ids = GroupMembership.objects.filter(user=user).values_list('group_id', flat=True)
        grb_ids = GroupResourceBinding.objects.filter(
            group_id__in=user_group_ids, content_type=ct_config,
        ).values_list('object_id', flat=True)
        base = base.filter(Q(pk__in=urb_ids) | Q(pk__in=grb_ids))
    records = base.distinct().order_by('-created_at')
    results = []
    for record in records:
        extraction = extract_model_names(record, context_kind)
        results.append({
            'config': record,
            'model_names': extraction.names,
            'parse_failed': extraction.parse_failed,
            'can_edit': user.is_superuser or user_has_role_on_object(user, record, min_level=2),
        })
    return results


class CatalogDatasetListView(LoginRequiredMixin, TemplateView):
    template_name = "catalog-dataset-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        active_format = self.request.GET.get('format', '').strip() or None
        view_mode = self.request.GET.get('view', 'list')
        if view_mode not in ('list', 'grid'):
            view_mode = 'list'
        q = self.request.GET.get('q', '').strip()

        sort, direction = parse_sort(self.request.GET)
        entries, all_formats, total_count = build_list_entries(
            user, 'catalog_dataset', 'data_format', active_format, q, sort, direction)
        params = {'format': active_format or '', 'q': q, 'view': view_mode,
                  'sort': self.request.GET.get('sort', ''), 'dir': self.request.GET.get('dir', ''),
                  'page': self.request.GET.get('page', '')}
        page = paginate(entries, params)

        context['entries'] = page['items']
        context['page'] = page
        context['sort'] = sort
        context['direction'] = direction
        context['sort_links'] = sort_links(params, sort, direction, ('name', 'type', 'version', 'public', 'created'))
        context['all_formats'] = all_formats
        context['active_format'] = active_format
        context['total_count'] = total_count
        context['filtered_count'] = len(entries)
        context['view_mode'] = view_mode
        context['is_admin'] = user.is_superuser
        context['is_public_view'] = not user.is_authenticated
        context['q'] = q
        context['configs_in_flight'] = _configs_in_flight(user, 'catalog_dataset') if user.is_authenticated else []
        return context
