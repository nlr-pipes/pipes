from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.views.generic import ListView

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.config.models import ConfigRecord
from pipes.domain.models import Entity
from pipes.family.models import FamilyKind


def _section_from_request(request):
    url_name = request.resolver_match.url_name if request.resolver_match else ''
    if url_name.startswith('myproject_'):
        return 'myproject'
    if url_name.startswith('mycatalog_model_'):
        return 'mycatalog_model'
    if url_name.startswith('mycatalog_dataset_'):
        return 'mycatalog_dataset'
    return ''


class ConfigRecordListView(LoginRequiredMixin, ListView):
    model = ConfigRecord
    template_name = 'config-record-list.html'
    context_object_name = 'config_records'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['right_sidebar_expanded'] = True
        ctx['section'] = _section_from_request(self.request)

        records = ctx['config_records']
        record_pks = [r.pk for r in records]
        ct_config = ContentType.objects.get_for_model(ConfigRecord)
        bindings = GroupResourceBinding.objects.filter(
            content_type=ct_config,
            object_id__in=record_pks,
        ).select_related('group')
        groups_by_record = {}
        for b in bindings:
            groups_by_record.setdefault(b.object_id, []).append(b.group)
        for record in records:
            record.collaborator_groups = groups_by_record.get(record.pk, [])

        # Derive anchor from entities M2M — most specific kind wins
        # Priority: project_run / model / model_run > project (need project for URL context)
        ANCHOR_PRIORITY = {'project': 0, 'project_run': 1, 'model': 2, 'model_run': 3}
        through = ConfigRecord.entities.through
        links = through.objects.filter(
            configrecord_id__in=record_pks,
        ).select_related('entity')
        entities_by_record = {}
        for link in links:
            entities_by_record.setdefault(link.configrecord_id, []).append(link.entity)

        # Bulk-fetch kind labels for all (family, kind) pairs present
        family_kind_pairs = {(e.family, e.kind) for ents in entities_by_record.values() for e in ents}
        kind_labels = {
            (fk.family, fk.kind): fk.label
            for fk in FamilyKind.objects.filter(
                family__in={p[0] for p in family_kind_pairs},
                kind__in={p[1] for p in family_kind_pairs},
            )
        }

        for record in records:
            entities = entities_by_record.get(record.pk, [])
            project = next((e for e in entities if e.kind == 'project'), None)
            candidates = [e for e in entities if e.kind in ANCHOR_PRIORITY]
            anchor = min(candidates, key=lambda e: ANCHOR_PRIORITY[e.kind], default=None)
            record.anchor_entity = anchor
            record.anchor_project = project
            if anchor:
                anchor.kind_label = kind_labels.get(
                    (anchor.family, anchor.kind),
                    anchor.kind.replace('_', ' ').title(),
                )

        ctx['q'] = self.request.GET.get('q', '').strip()
        return ctx

    def get_queryset(self):
        user = self.request.user
        section = _section_from_request(self.request)
        ct_config = ContentType.objects.get_for_model(ConfigRecord)

        family = self.request.session.get('active_family', 'default')

        if user.is_superuser:
            qs = ConfigRecord.objects.filter(is_catalog=False).distinct().order_by('-created_at')
        else:
            urb_ids = UserResourceBinding.objects.filter(
                user=user,
                content_type=ct_config,
            ).values_list('object_id', flat=True)
            user_group_ids = GroupMembership.objects.filter(
                user=user,
            ).values_list('group_id', flat=True)
            grb_ids = GroupResourceBinding.objects.filter(
                group_id__in=user_group_ids,
                content_type=ct_config,
            ).values_list('object_id', flat=True)
            from django.db.models import Q as _Q
            qs = ConfigRecord.objects.filter(
                _Q(pk__in=urb_ids) | _Q(pk__in=grb_ids),
                is_catalog=False,
            ).distinct().order_by('-created_at')

        if section == 'myproject':
            qs = qs.filter(family=family)

        q = self.request.GET.get('q', '').strip()
        if q:
            from django.db.models import Q as _Q
            qs = qs.filter(
                _Q(name__icontains=q) | _Q(data__icontains=q)
            ).distinct()
        return qs
