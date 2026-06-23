from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.views.generic import TemplateView

from pipes.access.models import GroupResourceBinding, UserResourceBinding
from pipes.catalog.models import CatalogEntry
from pipes.domain.models import Entity


class CatalogView(TemplateView):
    template_name = "catalog.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user

        model_qs = self._visible_entries(user, 'catalog_model')
        dataset_qs = self._visible_entries(user, 'catalog_dataset')

        context['recent_catalog_models'] = (
            model_qs.select_related('entity_version').order_by('-published_at')[:5]
        )
        context['recent_catalog_datasets'] = (
            dataset_qs.select_related('entity_version').order_by('-published_at')[:5]
        )
        context['total_models'] = model_qs.count()
        context['total_datasets'] = dataset_qs.count()
        context['total_entries'] = context['total_models'] + context['total_datasets']
        return context

    def _visible_entries(self, user, kind):
        public_q = Q(entity__kind=kind, is_public=True)

        if not user.is_authenticated:
            return CatalogEntry.objects.filter(public_q)

        if user.is_superuser:
            return CatalogEntry.objects.filter(entity__kind=kind)

        ct = ContentType.objects.get_for_model(Entity)
        direct_ids = UserResourceBinding.objects.filter(
            user=user, content_type=ct,
        ).values_list('object_id', flat=True)
        group_ids = GroupResourceBinding.objects.filter(
            content_type=ct,
            group__memberships__user=user,
        ).values_list('object_id', flat=True)

        private_q = Q(entity__kind=kind, is_public=False) & (
            Q(entity__pk__in=direct_ids) | Q(entity__pk__in=group_ids)
        )
        return CatalogEntry.objects.filter(public_q | private_q).distinct()
