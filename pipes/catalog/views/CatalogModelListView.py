from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.views.generic import TemplateView

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.utils import user_has_role_on_object
from pipes.catalog.config_intake import extract_model_names
from pipes.catalog.utils import get_curation_chips, get_visible_catalog_items
from pipes.config.models import ConfigRecord


def _configs_in_flight(user, context_kind):
    ct_config = ContentType.objects.get_for_model(ConfigRecord)
    base = ConfigRecord.objects.filter(
        is_catalog=True, context_kind=context_kind,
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


class CatalogModelListView(TemplateView):
    template_name = "catalog-model-list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        active_type = self.request.GET.get('type', '').strip() or None
        view_mode = self.request.GET.get('view', 'list')
        if view_mode not in ('list', 'grid'):
            view_mode = 'list'

        q = self.request.GET.get('q', '').strip()
        is_admin = user.is_superuser if hasattr(user, 'is_superuser') else False

        items = list(
            get_visible_catalog_items(
                user, 'catalog_model', curated_only=False,
                require_approved_public=not user.is_authenticated,
            )
            .select_related('entity_version')
        )

        all_types = sorted(set(
            e.entity_version.metadata.get('type', '')
            for e in items
            if e.entity_version.metadata.get('type', '')
        ))

        total_count = len(items)

        if active_type:
            entries = [e for e in items if e.entity_version.metadata.get('type') == active_type]
        else:
            entries = items

        if q:
            q_lower = q.lower()
            entries = [
                e for e in entries
                if q_lower in str(e.entity_version.metadata).lower()
            ]

        entries = sorted(
            entries,
            key=lambda e: (e.entity_version.metadata.get('name') or '').lower()
        )

        for entry in entries:
            entry.curation_chips = get_curation_chips(entry)

        context['entries'] = entries
        context['all_types'] = all_types
        context['active_type'] = active_type
        context['total_count'] = total_count
        context['filtered_count'] = len(entries)
        context['view_mode'] = view_mode
        context['is_admin'] = is_admin
        context['q'] = q
        context['configs_in_flight'] = _configs_in_flight(user, 'catalog_model') if user.is_authenticated else []
        return context
