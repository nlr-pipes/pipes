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
        if section == 'myspace':
            ctx['group_detail_url_name'] = 'myspace_access_group_detail'
        elif section == 'catalog':
            ctx['group_detail_url_name'] = 'catalog_access_group_detail'
        else:
            ctx['group_detail_url_name'] = 'access_group_detail'
        user = self.request.user

        if section == 'catalog':
            ctx['catalog_role_groups'] = self._build_catalog_roles(user)
        else:
            family = self.request.session.get('active_family', 'default')
            ctx['project_groups'] = self._build_project_roles(user, family)

        return ctx

    def _build_catalog_roles(self, user):
        from pipes.catalog.models import Catalog, CatalogGroup

        ct_catalog = ContentType.objects.get_for_model(Catalog)
        ct_catgroup = ContentType.objects.get_for_model(CatalogGroup)

        # Collect all catalog PKs the user has group access to
        catalog_bindings = list(
            GroupResourceBinding.objects.filter(
                group__memberships__user=user,
                content_type=ct_catalog,
            ).select_related('group').distinct()
        )
        catalog_ids = list({b.object_id for b in catalog_bindings})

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
            catalog_ids = list(set(catalog_ids + extra_catalog_ids))

        catalogs = {c.pk: c for c in Catalog.objects.filter(pk__in=catalog_ids)}

        # Membership role lookup
        all_group_ids = list(
            {b.group_id for b in catalog_bindings} |
            {b.group_id for b in catgroup_bindings}
        )
        membership_role = {
            m.group_id: m.role
            for m in GroupMembership.objects.filter(
                user=user, group_id__in=all_group_ids,
            ).select_related('role')
        }

        # CatalogGroup objects for each catalog
        catalog_groups_by_catalog = {}
        for cg in CatalogGroup.objects.filter(catalog_id__in=catalog_ids).order_by('order', 'name'):
            catalog_groups_by_catalog.setdefault(cg.catalog_id, []).append(cg)

        # Build per-catalog rows
        result = []
        for catalog in sorted(catalogs.values(), key=lambda c: c.name):
            # Direct catalog-level access groups
            catalog_rows = []
            for b in catalog_bindings:
                if b.object_id == catalog.pk:
                    role = membership_role.get(b.group_id)
                    if role:
                        catalog_rows.append({'group': b.group, 'role': role})

            # CatalogGroup-level access groups
            cg_section = []
            for cg in catalog_groups_by_catalog.get(catalog.pk, []):
                cg_rows = []
                for b in catgroup_bindings:
                    if b.object_id == cg.pk:
                        role = membership_role.get(b.group_id)
                        if role:
                            cg_rows.append({'group': b.group, 'role': role})
                if cg_rows:
                    cg_section.append({'catalog_group': cg, 'rows': cg_rows})

            if catalog_rows or cg_section:
                result.append({
                    'catalog': catalog,
                    'catalog_rows': catalog_rows,
                    'cg_section': cg_section,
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
