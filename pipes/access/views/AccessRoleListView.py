from itertools import groupby

from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.views.generic import TemplateView

from pipes.access.models import GroupMembership, GroupResourceBinding, UserResourceBinding
from pipes.access.views.AccessGroupListView import _section_from_request, _group_detail_url
from pipes.domain.models import Entity


class AccessRoleListView(LoginRequiredMixin, TemplateView):
    template_name = "access-role-list.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        section = _section_from_request(self.request)
        ctx['section'] = section
        if section == 'myproject':
            ctx['group_detail_url_name'] = 'myproject_access_group_detail'
        elif section == 'mycatalog':
            ctx['group_detail_url_name'] = 'mycatalog_access_group_detail'
        else:
            ctx['group_detail_url_name'] = 'access_group_detail'
        user = self.request.user

        q = self.request.GET.get('q', '').strip()
        ctx['q'] = q

        if section == 'mycatalog':
            groups = self._build_catalog_roles(user)
            if q:
                q_lower = q.lower()
                groups = [
                    g for g in groups
                    if q_lower in g['catalog'].name.lower()
                    or q_lower in (g['catalog'].description or '').lower()
                ]
            ctx['catalog_role_groups'] = groups
        else:
            family = self.request.session.get('active_family', 'default')
            groups = self._build_project_roles(user, family)
            if q:
                q_lower = q.lower()
                groups = [
                    g for g in groups
                    if q_lower in g['project'].name.lower()
                    or q_lower in (
                        (g['project'].current_version.metadata.get('description') or '')
                        if g['project'].current_version else ''
                    ).lower()
                ]
            ctx['project_groups'] = groups

        return ctx

    def _build_catalog_roles(self, user):
        from pipes.access.models import AccessRole
        from pipes.catalog.models import Catalog, CatalogGroup, CatalogUngroupedScope

        ct_catalog = ContentType.objects.get_for_model(Catalog)
        ct_catgroup = ContentType.objects.get_for_model(CatalogGroup)
        ct_ungrouped = ContentType.objects.get_for_model(CatalogUngroupedScope)

        # Superusers see all catalogs with implicit Admin role
        if user.is_superuser:
            admin_role = AccessRole.objects.filter(level=5).first()
            catalogs = {c.pk: c for c in Catalog.objects.all().order_by('name')}
            catalog_groups_by_catalog = {}
            for cg in CatalogGroup.objects.filter(catalog_id__in=catalogs).order_by('order', 'name'):
                catalog_groups_by_catalog.setdefault(cg.catalog_id, []).append(cg)
            result = []
            for catalog in catalogs.values():
                flat_rows = [{'catalog_group': None, 'group': None, 'role': admin_role}]
                for cg in catalog_groups_by_catalog.get(catalog.pk, []):
                    flat_rows.append({'catalog_group': cg, 'group': None, 'role': admin_role})
                result.append({'catalog': catalog, 'rows': flat_rows, 'total_rows': len(flat_rows)})
            return result

        # Collect catalog PKs via UserResourceBinding (creator auto-binding)
        urb_bindings = list(
            UserResourceBinding.objects.filter(user=user, content_type=ct_catalog)
            .select_related('role')
        )
        urb_catalog_ids = {b.object_id: b.role for b in urb_bindings}

        # Collect catalog PKs via GroupResourceBinding (group membership)
        catalog_bindings = list(
            GroupResourceBinding.objects.filter(
                group__memberships__user=user,
                content_type=ct_catalog,
            ).select_related('group').distinct()
        )
        grb_catalog_ids = {b.object_id for b in catalog_bindings}

        # Also collect catalog PKs reachable via CatalogGroup bindings
        catgroup_bindings = list(
            GroupResourceBinding.objects.filter(
                group__memberships__user=user,
                content_type=ct_catgroup,
            ).select_related('group').distinct()
        )
        catgroup_ids = list({b.object_id for b in catgroup_bindings})
        if catgroup_ids:
            extra_catalog_ids = list(
                CatalogGroup.objects.filter(pk__in=catgroup_ids)
                .values_list('catalog_id', flat=True)
            )
            grb_catalog_ids.update(extra_catalog_ids)

        # Also collect catalog PKs reachable via CatalogUngroupedScope bindings
        ungrouped_bindings = list(
            GroupResourceBinding.objects.filter(
                group__memberships__user=user,
                content_type=ct_ungrouped,
            ).select_related('group').distinct()
        )
        ungrouped_scope_ids = list({b.object_id for b in ungrouped_bindings})
        ungrouped_catalog_id_by_scope_id = {}
        if ungrouped_scope_ids:
            ungrouped_catalog_id_by_scope_id = dict(
                CatalogUngroupedScope.objects.filter(pk__in=ungrouped_scope_ids)
                .values_list('pk', 'catalog_id')
            )
            grb_catalog_ids.update(ungrouped_catalog_id_by_scope_id.values())

        all_catalog_ids = list(set(urb_catalog_ids) | grb_catalog_ids)
        catalogs = {c.pk: c for c in Catalog.objects.filter(pk__in=all_catalog_ids)}

        # Membership role lookup for group bindings
        all_group_ids = list(
            {b.group_id for b in catalog_bindings} |
            {b.group_id for b in catgroup_bindings} |
            {b.group_id for b in ungrouped_bindings}
        )
        membership_role = {
            m.group_id: m.role
            for m in GroupMembership.objects.filter(
                user=user, group_id__in=all_group_ids,
            ).select_related('role')
        }

        # CatalogGroup objects for each catalog
        catalog_groups_by_catalog = {}
        for cg in CatalogGroup.objects.filter(catalog_id__in=all_catalog_ids).order_by('order', 'name'):
            catalog_groups_by_catalog.setdefault(cg.catalog_id, []).append(cg)

        # Build per-catalog flat rows
        result = []
        for catalog in sorted(catalogs.values(), key=lambda c: c.name):
            flat_rows = []

            # URB row: creator/direct binding — no access group
            urb_role = urb_catalog_ids.get(catalog.pk)
            if urb_role:
                flat_rows.append({
                    'catalog_group': None,
                    'group': None,
                    'role': urb_role,
                })

            # Direct catalog-level access groups (catalog_group=None)
            for b in catalog_bindings:
                if b.object_id == catalog.pk:
                    role = membership_role.get(b.group_id)
                    if role:
                        flat_rows.append({
                            'catalog_group': None,
                            'group': b.group,
                            'role': role,
                        })

            # CatalogUngroupedScope-bound access groups (catalog_group=None — no dedicated
            # column for "ungrouped"; distinguishable from the direct-catalog rows above
            # only by which GroupResourceBinding produced them)
            for b in ungrouped_bindings:
                if ungrouped_catalog_id_by_scope_id.get(b.object_id) == catalog.pk:
                    role = membership_role.get(b.group_id)
                    if role:
                        flat_rows.append({
                            'catalog_group': None,
                            'group': b.group,
                            'role': role,
                        })

            # CatalogGroup rows — explicit GRB if present, otherwise inherit catalog-level role
            inherited_role = urb_role or next(
                (membership_role.get(b.group_id) for b in catalog_bindings if b.object_id == catalog.pk),
                None,
            )
            for cg in catalog_groups_by_catalog.get(catalog.pk, []):
                cg_grb_rows = [
                    {'catalog_group': cg, 'group': b.group, 'role': membership_role.get(b.group_id)}
                    for b in catgroup_bindings
                    if b.object_id == cg.pk and membership_role.get(b.group_id)
                ]
                if cg_grb_rows:
                    flat_rows.extend(cg_grb_rows)
                elif inherited_role:
                    flat_rows.append({
                        'catalog_group': cg,
                        'group': None,
                        'role': inherited_role,
                    })

            if flat_rows:
                result.append({
                    'catalog': catalog,
                    'rows': flat_rows,
                    'total_rows': len(flat_rows),
                })

        return result

    def _build_project_roles(self, user, family):
        project_ct = ContentType.objects.get_for_model(Entity)
        rows = []

        # Direct bindings (UserResourceBinding)
        direct_bindings = list(
            UserResourceBinding.objects.filter(user=user, content_type=project_ct)
            .select_related('role')
        )
        if direct_bindings:
            direct_entity_map = {
                e.pk: e
                for e in Entity.objects.filter(
                    pk__in=[b.object_id for b in direct_bindings],
                    kind='project',
                    family=family,
                )
            }
            for b in direct_bindings:
                project = direct_entity_map.get(b.object_id)
                if project:
                    rows.append({
                        'project': project,
                        'group': None,
                        'group_label': 'Direct',
                        'role': b.role,
                        'role_description': b.role.description or '—',
                    })

        # Group bindings (GroupResourceBinding via user's memberships)
        group_bindings = list(
            GroupResourceBinding.objects.filter(
                group__memberships__user=user,
                content_type=project_ct,
            ).select_related('group').distinct()
        )

        if group_bindings:
            group_entity_map = {
                e.pk: e
                for e in Entity.objects.filter(
                    pk__in=[b.object_id for b in group_bindings],
                    kind='project',
                    family=family,
                )
            }
            membership_role = {
                m.group_id: m.role
                for m in GroupMembership.objects.filter(
                    user=user,
                    group_id__in=[b.group_id for b in group_bindings],
                ).select_related('role')
            }
            for b in group_bindings:
                project = group_entity_map.get(b.object_id)
                role = membership_role.get(b.group_id)
                if project and role:
                    rows.append({
                        'project': project,
                        'group': b.group,
                        'group_label': b.group.name,
                        'role': role,
                        'role_description': role.description or '—',
                    })

        rows.sort(key=lambda r: (r['project'].name, r['group_label']))

        project_groups = []
        for project, group_rows in groupby(rows, key=lambda r: r['project'].pk):
            group_rows = list(group_rows)
            project_groups.append({
                'project': group_rows[0]['project'],
                'rowspan': len(group_rows),
                'rows': [
                    {
                        'group': r['group'],
                        'group_label': r['group_label'],
                        'role': r['role'],
                        'role_description': r['role_description'],
                    }
                    for r in group_rows
                ],
            })

        return project_groups
