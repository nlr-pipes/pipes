"""What a viewer can do on one catalog item, and which role grants it.

Feeds the "Your access" card on the catalog item page (ADR 0029 §7, §9).
"""
from django.contrib.contenttypes.models import ContentType

from pipes.catalog.helpers.visibility import (
    can_see_pending, is_catalog_admin, user_can_curate_item, user_can_edit_master,
)


def _grants_on(user, resource, where):
    """Roles `user` holds directly (UserResourceBinding) or through an access
    group (GroupResourceBinding + GroupMembership) on `resource`."""
    from pipes.access.models import GroupMembership, UserResourceBinding
    ct = ContentType.objects.get_for_model(type(resource))
    grants = [
        {'where': where, 'via': 'Direct (creator)', 'role': b.role.name, 'level': b.role.level}
        for b in UserResourceBinding.objects.filter(
            user=user, content_type=ct, object_id=resource.pk).select_related('role')
    ]
    grants += [
        {'where': where, 'via': m.group.name, 'role': m.role.name, 'level': m.role.level}
        for m in GroupMembership.objects.filter(
            user=user,
            group__resource_bindings__content_type=ct,
            group__resource_bindings__object_id=resource.pk,
        ).select_related('group', 'role').distinct()
    ]
    return grants


def describe_item_access(user, item, kind_label):
    """Return {'is_superuser', 'grants', 'capabilities', 'allowed_capabilities',
    'section_label'} for the "Your access" card, which lists only
    `allowed_capabilities`. `grants` lists every role the user holds on the catalog,
    the item's section and the master; `capabilities` says what each permission
    allows and, when it's missing, which role would grant it."""
    from pipes.catalog.models import CatalogUngroupedScope

    catalog = item.catalog
    section_label = f'Section "{item.group.name}"' if item.group_id else 'Ungrouped Items section'
    grants = _grants_on(user, catalog, f'Catalog "{catalog.name}"')
    if item.group_id:
        grants += _grants_on(user, item.group, section_label)
    else:
        scope = CatalogUngroupedScope.objects.filter(catalog=catalog).first()
        if scope is not None:
            grants += _grants_on(user, scope, section_label)
    grants += _grants_on(user, item.entity, f'{kind_label} master')

    curate_how = (f'Needs the Curator or Admin role on this catalog, or on the {section_label}.')
    capabilities = [
        {'label': 'Curate this item: edit the pending version, change its status, approve it for public',
         'allowed': user_can_curate_item(user, item), 'how': curate_how},
        {'label': 'See the pending version and the curation history',
         'allowed': can_see_pending(user, item),
         'how': 'Needs Curator or Admin on this catalog or its section.'},
        {'label': 'Add, archive or remove items in this catalog',
         'allowed': is_catalog_admin(user, catalog),
         'how': 'Needs the Admin role on this catalog.'},
        {'label': f'Edit the {kind_label.lower()} master version',
         'allowed': user_can_edit_master(user, item.entity),
         'how': ('The master is retired.' if not item.entity.is_active
                 else 'Needs Editor or higher on the master.')},
    ]
    return {
        'is_superuser': bool(getattr(user, 'is_superuser', False)),
        'grants': sorted(grants, key=lambda g: (g['where'], -g['level'], g['via'])),
        'capabilities': capabilities,
        'allowed_capabilities': [c for c in capabilities if c['allowed']],
        'section_label': section_label,
    }
