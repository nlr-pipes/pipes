from django.contrib.contenttypes.models import ContentType
from django.shortcuts import render

from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding


def get_user_role_on_object(user, obj):
    if not getattr(user, 'pk', None):
        return None
    ct = ContentType.objects.get_for_model(obj)

    direct = UserResourceBinding.objects.filter(
        user=user, content_type=ct, object_id=obj.pk
    ).select_related('role').first()

    group_roles = GroupMembership.objects.filter(
        user=user,
        group__resource_bindings__content_type=ct,
        group__resource_bindings__object_id=obj.pk,
    ).select_related('role').values_list('role__level', 'role__name', 'role__pk')

    candidates = []
    if direct:
        candidates.append(direct.role)
    for level, name, pk in group_roles:
        candidates.append(AccessRole(pk=pk, name=name, level=level))

    if not candidates:
        return None
    return max(candidates, key=lambda r: r.level)


def user_has_role_on_object(user, obj, min_level):
    """True if `user` holds at least `min_level` on `obj`. A superuser holds every
    level on every object, so no caller needs its own superuser check."""
    if getattr(user, 'is_superuser', False) and getattr(user, 'is_active', True):
        return True
    role = get_user_role_on_object(user, obj)
    return role is not None and role.level >= min_level


def user_level_in_group(user, group):
    """Return the user's role level in the group, or 0 if not a member.

    Superusers get an implicit Admin (level 5) on every group, regardless
    of membership — mirrors the "superuser sees/manages everything" rule
    applied elsewhere (e.g. catalogs in AccessRoleListView).
    """
    if not getattr(user, 'pk', None):
        return 0
    if getattr(user, 'is_superuser', False):
        return 5
    membership = GroupMembership.objects.filter(
        user=user, group=group
    ).select_related('role').first()
    return membership.role.level if membership else 0


def user_is_group_member(user, group):
    """Return True if `user` is a superuser or holds any GroupMembership in `group`."""
    if not getattr(user, 'pk', None):
        return False
    if getattr(user, 'is_superuser', False):
        return True
    return GroupMembership.objects.filter(user=user, group=group).exists()


def user_is_admin_on_every_binding(user, group, excluding_resource=None):
    """Return True if `user` may edit `group`'s membership from a resource page.

    Editing a group's roster changes access on EVERY resource the group is bound to, so
    being resource-admin on just the one resource in the URL is not enough. The user must
    be a superuser, OR group-internal Admin (level >= 5) of `group`, OR resource-admin
    (level >= 5) on every resource `group` is bound to other than `excluding_resource`
    (the resource whose own admin gate the caller has already checked).
    """
    # Local import — pipes.catalog depends on pipes.access, not the other way around.
    from pipes.catalog.models import CatalogGroup, CatalogUngroupedScope

    if getattr(user, 'is_superuser', False):
        return True
    if user_level_in_group(user, group) >= 5:
        return True

    excluded_key = None
    if excluding_resource is not None:
        excluded_key = (ContentType.objects.get_for_model(excluding_resource).pk, excluding_resource.pk)

    for binding in GroupResourceBinding.objects.filter(group=group).select_related('content_type'):
        if (binding.content_type_id, binding.object_id) == excluded_key:
            continue
        model = binding.content_type.model_class()
        resource = model.objects.filter(pk=binding.object_id).first() if model else None
        if resource is None:
            # Dangling binding to a deleted resource grants nothing; nothing to protect.
            continue
        if isinstance(resource, CatalogGroup):
            # A CatalogGroup has no own-admin concept — its admin is its parent Catalog's.
            resource = resource.catalog
        elif isinstance(resource, CatalogUngroupedScope):
            # Likewise, a CatalogUngroupedScope's admin is its parent Catalog's.
            resource = resource.catalog
        if not user_has_role_on_object(user, resource, min_level=5):
            return False
    return True


def collaborators_context(
    request, resource, add_url_name=None, revoke_url_name=None, revoke_url_prefix_args=None, add_url_prefix_args=None,
    create_url_name=None, member_add_url_name=None, member_remove_url_name=None, member_role_update_url_name=None,
    invite_create_url_name=None, invite_send_url_name=None, invite_revoke_url_name=None, invite_update_url_name=None,
    url_pk_override=None,
):
    """Return template context dict for the collaborators panel on any resource.

    All URL-name parameters are optional and default to None — existing callers that only
    pass `add_url_name`/`revoke_url_name` (e.g. config/domain collaborator panels) continue
    to work unchanged; the new annotations/keys are simply absent when their URL names are
    not supplied.

    `invite_create_url_name`/`invite_send_url_name`/`invite_revoke_url_name`/`invite_update_url_name`
    mirror the `member_*_url_name` family but for `AccessInvitation` rows — each bound
    group gets its own pending/sent/expired/revoked/accepted invitations (`gb.invitations`,
    each annotated with `.effective_status` and, where the corresponding URL name was
    supplied, `.send_url`/`.revoke_url`/`.update_url`) plus a per-group `gb.invite_create_url`.
    Only computed when at least one of these is supplied, so callers that don't support
    invitations inline (e.g. Entity/ConfigRecord's simple attach/detach panel) pay nothing.

    `url_pk_override`, when not None, replaces `resource.pk` as the final path segment in
    every generated URL, while bindings are still queried against `resource` itself. Needed
    for a resource whose URL scheme has no id segment of its own — e.g. CatalogUngroupedScope,
    where the URLs are keyed only on the parent Catalog's pk (one scope per catalog).
    """
    from django.urls import reverse
    # Local import to avoid a hard app-ordering import at module scope (pipes.catalog depends
    # on pipes.access, not the other way around).
    from pipes.catalog.models import Catalog, CatalogGroup, CatalogUngroupedScope
    from pipes.access.helpers.invitations import effective_status
    from pipes.access.models import AccessInvitation

    url_pk = resource.pk if url_pk_override is None else url_pk_override
    ct = ContentType.objects.get_for_model(resource)

    group_bindings = list(GroupResourceBinding.objects.filter(
        content_type=ct, object_id=resource.pk
    ).select_related('group'))

    collaborator_rows = []
    seen = set()

    # UserResourceBinding rows are internal auto-bindings (e.g. creator gets Admin on save).
    # They are not displayed — all user-visible access goes through group memberships.

    bound_group_ids = [gb.group_id for gb in group_bindings]
    memberships_by_group = {}
    for m in GroupMembership.objects.filter(
        group_id__in=bound_group_ids
    ).select_related('user', 'user__profile__organization', 'role', 'group').order_by('user__email'):
        memberships_by_group.setdefault(m.group_id, []).append(m)

    for gb in group_bindings:
        for m in memberships_by_group.get(gb.group_id, []):
            key = (m.user_id, gb.group_id)
            if key not in seen:
                seen.add(key)
                collaborator_rows.append({'user': m.user, 'role': m.role, 'group': gb.group})

    collaborator_rows.sort(key=lambda r: (r['group'].name if r['group'] else '', r['user'].email))

    ctx = {
        'group_bindings': group_bindings,
        'collaborator_rows': collaborator_rows,
        'user_groups': (
            AccessGroup.objects.filter(memberships__user=request.user).distinct()
            if request.user.is_authenticated else AccessGroup.objects.none()
        ),
        'is_admin': request.user.is_superuser or user_has_role_on_object(request.user, resource, min_level=5),
        'creator': getattr(resource, 'created_by', None),
        'resource': resource,
        'roles': AccessRole.objects.all().order_by('level'),
    }
    if add_url_name:
        add_prefix = list(add_url_prefix_args) if add_url_prefix_args else []
        ctx['collab_add_url'] = reverse(add_url_name, args=add_prefix + [url_pk])
    if create_url_name:
        create_prefix = list(add_url_prefix_args) if add_url_prefix_args else []
        ctx['collab_create_url'] = reverse(create_url_name, args=create_prefix + [url_pk])
    if revoke_url_name:
        ctx['revoke_url_name'] = revoke_url_name
        prefix = list(revoke_url_prefix_args) if revoke_url_prefix_args else []
        for gb in group_bindings:
            gb.revoke_url = reverse(revoke_url_name, args=prefix + [url_pk, gb.group_id])
            gb.members = memberships_by_group.get(gb.group_id, [])
            if member_add_url_name:
                gb.member_add_url = reverse(member_add_url_name, args=prefix + [url_pk, gb.group_id])
            for m in gb.members:
                if member_remove_url_name:
                    m.remove_url = reverse(member_remove_url_name, args=prefix + [url_pk, gb.group_id, m.user_id])
                if member_role_update_url_name:
                    m.role_update_url = reverse(
                        member_role_update_url_name, args=prefix + [url_pk, gb.group_id, m.user_id]
                    )
            if invite_create_url_name or invite_send_url_name or invite_revoke_url_name or invite_update_url_name:
                invitations = list(
                    AccessInvitation.objects.filter(group_id=gb.group_id)
                    .select_related('role', 'invited_by').order_by('-created_at')
                )
                for invitation in invitations:
                    invitation.effective_status = effective_status(invitation)
                    if invite_send_url_name:
                        invitation.send_url = reverse(
                            invite_send_url_name, args=prefix + [url_pk, gb.group_id, invitation.pk]
                        )
                    if invite_revoke_url_name:
                        invitation.revoke_url = reverse(
                            invite_revoke_url_name, args=prefix + [url_pk, gb.group_id, invitation.pk]
                        )
                    if invite_update_url_name:
                        invitation.update_url = reverse(
                            invite_update_url_name, args=prefix + [url_pk, gb.group_id, invitation.pk]
                        )
                gb.invitations = invitations
                if invite_create_url_name:
                    gb.invite_create_url = reverse(invite_create_url_name, args=prefix + [url_pk, gb.group_id])

    if isinstance(resource, CatalogGroup):
        ctx['modal_key'] = f'group-{resource.pk}'
    elif isinstance(resource, CatalogUngroupedScope):
        ctx['modal_key'] = 'ungrouped'
    elif isinstance(resource, Catalog):
        ctx['modal_key'] = 'catalog-wide'

    return ctx


def last_admin_check(resource, exclude_grb_pk=None):
    """Return True if at least one Admin binding (level >= 5) would remain after exclusion."""
    ct = ContentType.objects.get_for_model(resource)

    if UserResourceBinding.objects.filter(
        content_type=ct, object_id=resource.pk, role__level__gte=5
    ).exists():
        return True

    grb_qs = GroupResourceBinding.objects.filter(content_type=ct, object_id=resource.pk)
    if exclude_grb_pk:
        grb_qs = grb_qs.exclude(pk=exclude_grb_pk)

    return GroupMembership.objects.filter(
        role__level__gte=5,
        group__resource_bindings__in=grb_qs,
    ).exists()


def create_and_bind_group(user, resource, name, description=None):
    """Create an AccessGroup, grant `user` Admin on it, and bind it to `resource`."""
    group = AccessGroup.objects.create(name=name, description=description or None)
    admin_role = AccessRole.objects.get(name='Admin')
    GroupMembership.objects.create(user=user, group=group, role=admin_role)
    ct = ContentType.objects.get_for_model(resource)
    GroupResourceBinding.objects.create(group=group, content_type=ct, object_id=resource.pk)
    return group


def resolve_user_by_email(email):
    """Return (user, error) for an exact, case-insensitive email match of an active
    user. Membership is added by typing a known address, never by browsing users."""
    from django.contrib.auth.models import User

    email = (email or '').strip()
    if not email:
        return None, 'Please enter the email address of the user to add.'
    matches = list(User.objects.filter(email__iexact=email, is_active=True)[:2])
    if len(matches) != 1:
        return None, 'No active user was found with that email address.'
    return matches[0], None


def add_group_member(group, email, role_id):
    """Add the user with this exact email to `group` with the given role.
    Returns an error string, or None on success."""
    if not role_id:
        return 'Please select a role.'
    user, error = resolve_user_by_email(email)
    if error:
        return error
    try:
        role = AccessRole.objects.get(pk=role_id)
    except AccessRole.DoesNotExist:
        return 'Role not found.'

    _, created = GroupMembership.objects.get_or_create(
        user=user, group=group, defaults={'role': role},
    )
    if not created:
        return f'{user} is already a member of {group}.'
    return None


def remove_group_member(group, user_id):
    """Remove a user's membership from `group`. Returns an error string, or None on success/no-op."""
    resource = group_membership_change_blocked_by(group, user_id, new_role=None)
    if resource is not None:
        return f'Cannot remove: {resource} would be left with no Admin.'
    GroupMembership.objects.filter(group=group, user_id=user_id).delete()
    return None


def update_group_member_role(group, user_id, role_id):
    """Change a user's role within `group`. Returns an error string, or None on success."""
    try:
        role = AccessRole.objects.get(pk=role_id)
    except AccessRole.DoesNotExist:
        return 'Role not found.'

    resource = group_membership_change_blocked_by(group, user_id, new_role=role)
    if resource is not None:
        return f'Cannot remove: {resource} would be left with no Admin.'

    GroupMembership.objects.filter(group=group, user_id=user_id).update(role=role)
    return None


def _last_admin_check_excluding_membership(resource, group, user_id, new_role):
    """Return True if at least one Admin binding (level >= 5) would remain on `resource`
    if the (group, user_id) membership's role were substituted with `new_role`
    (or removed entirely, if `new_role` is None), while evaluating admin coverage.
    """
    ct = ContentType.objects.get_for_model(resource)

    if UserResourceBinding.objects.filter(
        content_type=ct, object_id=resource.pk, role__level__gte=5
    ).exists():
        return True

    new_level = new_role.level if new_role is not None else 0

    grb_qs = GroupResourceBinding.objects.filter(content_type=ct, object_id=resource.pk)
    for membership in GroupMembership.objects.filter(
        group__resource_bindings__in=grb_qs,
    ).select_related('role'):
        if membership.group_id == group.pk and membership.user_id == int(user_id):
            level = new_level
        else:
            level = membership.role.level
        if level >= 5:
            return True

    return False


def group_membership_change_blocked_by(group, user_id, new_role):
    """Return the first resource bound to `group` that would be left with zero Admin
    coverage if this user's membership in this group were removed (new_role=None) or
    changed to `new_role`. Returns None if every bound resource stays covered.

    Only an edit that takes this membership FROM Admin level (>= 5) to below it can remove
    Admin coverage. If the membership is not currently Admin-level (or the new role still
    is), the edit cannot reduce any bound resource's coverage, so nothing is blocked — this
    matters for resources with no own-admin concept (e.g. a CatalogGroup), whose coverage
    is zero before and after an unrelated edit and must not freeze the group's roster.
    """
    current = GroupMembership.objects.filter(group=group, user_id=user_id).select_related('role').first()
    if current is None or current.role.level < 5:
        return None
    if new_role is not None and new_role.level >= 5:
        return None

    for binding in GroupResourceBinding.objects.filter(group=group):
        resource = binding.content_type.get_object_for_this_type(pk=binding.object_id)
        if not _last_admin_check_excluding_membership(resource, group, user_id, new_role):
            return resource
    return None


def mirror_group_binding_add(group, resources):
    """Create a GroupResourceBinding for `group` on each of `resources`, if not already present."""
    for resource in resources:
        ct = ContentType.objects.get_for_model(resource)
        GroupResourceBinding.objects.get_or_create(
            group=group, content_type=ct, object_id=resource.pk,
        )


def mirror_group_binding_revoke(group, resources):
    """Delete the GroupResourceBinding for `group` on each of `resources`, if present."""
    for resource in resources:
        ct = ContentType.objects.get_for_model(resource)
        GroupResourceBinding.objects.filter(
            group=group, content_type=ct, object_id=resource.pk,
        ).delete()


def render_collaborators_partial(
    request, resource, add_url_name, revoke_url_name, error=None, revoke_url_prefix_args=None, add_url_prefix_args=None,
    create_url_name=None, member_add_url_name=None, member_remove_url_name=None, member_role_update_url_name=None,
    invite_create_url_name=None, invite_send_url_name=None, invite_revoke_url_name=None, invite_update_url_name=None,
    is_admin_override=None, url_pk_override=None, template_name='partials/collaborators.html',
    extra_context=None, notice=None,
):
    """Render the collaborators panel partial (HTMX POST response).

    Accepts the same optional URL names as `collaborators_context` so the re-rendered
    panel keeps every control the GET view rendered. `is_admin_override`, when not None,
    replaces the computed `is_admin` — needed for resources whose admin is inherited
    (a CatalogGroup's admin is its parent Catalog's). `url_pk_override` is forwarded to
    `collaborators_context` unchanged — see its docstring. `template_name` defaults to
    the modal-shaped `partials/collaborators.html` — every existing caller keeps its
    current behavior unchanged; pass `'partials/curation-section-access.html'` to render
    the catalog Manage page's inline (no-modal) shape instead. `extra_context` is merged
    into the template context last, for controls only some callers render (the catalog
    Manage page's per-section reminder-email button).
    """
    import json as _json
    ctx = collaborators_context(
        request, resource, add_url_name, revoke_url_name,
        revoke_url_prefix_args=revoke_url_prefix_args,
        add_url_prefix_args=add_url_prefix_args,
        create_url_name=create_url_name,
        member_add_url_name=member_add_url_name,
        member_remove_url_name=member_remove_url_name,
        member_role_update_url_name=member_role_update_url_name,
        invite_create_url_name=invite_create_url_name,
        invite_send_url_name=invite_send_url_name,
        invite_revoke_url_name=invite_revoke_url_name,
        invite_update_url_name=invite_update_url_name,
        url_pk_override=url_pk_override,
    )
    if is_admin_override is not None:
        ctx['is_admin'] = is_admin_override
    ctx['error'] = error
    ctx['notice'] = notice  # a success sentence shown above the panel (ADR 0044)
    # Which modal (if any) this POST originated from — lets the inline curation-page
    # template echo an error back into the still-open modal via an out-of-band swap,
    # rather than only updating the hidden panel behind it.
    ctx['modal_source'] = request.POST.get('_modal_source')
    if extra_context:
        ctx.update(extra_context)
    response = render(request, template_name, ctx)
    if not error:
        response['HX-Trigger'] = _json.dumps({'collaboratorGranted': True})
    return response
