from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import collaborators_context
from pipes.catalog.helpers.utils import build_catalog_item_record_info, get_user_role_on_catalog_item, get_visible_catalog_items
from pipes.family.helpers.metadata_display import build_metadata_sections, build_team_contact_sections
from pipes.family.utils import get_catalog_schema_class, get_kind_label


class CatalogModelDetailView(View):
    """Anonymous visitors may view an item here only once it's curated AND
    approved_public (the `curated_only=True, require_approved_public=True`
    fast path below — ADR 0023, "curated" alone is an internal-review state,
    not clearance for public internet exposure), and only if it belongs to a
    public catalog (enforced by get_visible_catalog_items). The
    not-yet-fully-public fallback path requires a Curator/Admin role, which
    an anonymous user can never hold, so it naturally 404s for them instead
    of exposing it. Also renders in a narrow, sidebar-free layout for
    anonymous visitors (ctx['is_public_view']), same convention as the
    catalog list/browse pages."""
    def get(self, request, pk, *args, **kwargs):
        is_public_view = not request.user.is_authenticated
        role = None
        # First attempt: curated (+ approved_public for anonymous) fast path for non-admins
        qs = get_visible_catalog_items(
            request.user, 'catalog_model', curated_only=True, require_approved_public=is_public_view,
        )
        entry = qs.select_related('entity', 'entity_version', 'created_by', 'entity_version__updated_by').prefetch_related(
            'catalog_groups', 'catalogs'
        ).filter(pk=pk).first()

        if entry is None:
            # Item not found in curated set — check if user is admin and item exists but not yet curated
            qs_all = get_visible_catalog_items(request.user, 'catalog_model', curated_only=False)
            entry = get_object_or_404(
                qs_all.select_related('entity', 'entity_version', 'created_by', 'entity_version__updated_by')
                .prefetch_related('catalog_groups', 'catalogs'),
                pk=pk,
            )
            role = get_user_role_on_catalog_item(request.user, entry)
            # Admin or Curator may view an item not yet curated (e.g. a group-scoped
            # Curator reviewing an item in their own section, ADR 0020/0021).
            if not request.user.is_superuser and (role is None or role.level < 4):
                from django.http import Http404
                raise Http404

        entity = entry.entity
        if role is None:
            role = get_user_role_on_catalog_item(request.user, entry)
        is_admin = request.user.is_superuser or (role is not None and role.level >= 5)

        meta = entry.entity_version.metadata
        schema_class = get_catalog_schema_class(entity.family, 'catalog_model')
        ctx = {
            'entry': entry,
            'entity': entity,
            'meta': meta,
            'metadata_sections': build_metadata_sections(meta, schema_class),
            'team_contact_sections': build_team_contact_sections(meta, schema_class),
            'is_public_view': is_public_view,
            # The page's active_family session context (via active_family_context)
            # never populates for an anonymous request, and a catalog can mix
            # items from several families anyway — so resolve this item's own
            # kind label directly from its own entity.family (always correct,
            # stored permanently on the Entity row at creation time), rather
            # than relying on kind_labels/kind_labels_singular from the session.
            'kind_label': get_kind_label(entity.family, 'catalog_model'),
            'kind_label_plural': get_kind_label(entity.family, 'catalog_model', plural=True),
        }
        if is_public_view:
            # No Sources/Collaborators/Record Info column, no site-level sidebars —
            # the public template branch renders only the metadata table.
            ctx['left_sidebar_hidden'] = True
            ctx['right_sidebar_hidden'] = True
            # An item can belong to more than one Catalog; for the "back to
            # catalog" link we only care about the public one that made this
            # item reachable to an anonymous visitor in the first place.
            public_catalog = entry.catalogs.filter(is_public=True).first()
            ctx['public_catalog'] = public_catalog
            if public_catalog is not None:
                ctx['public_catalog_group'] = next(
                    (g for g in entry.catalog_groups.all() if g.catalog_id == public_catalog.pk), None,
                )
        else:
            ctx.update(collaborators_context(
                request, entity,
                add_url_name='entity_access_group_add',
                revoke_url_name='entity_access_group_revoke',
            ))
            source_configs = entity.configs.filter(context_kind='catalog_model').order_by('-created_at')
            ctx['record_info'] = build_catalog_item_record_info(
                entry, source_configs, config_url_name='mycatalog_model_config_record_update',
                user=request.user,
            )
        ctx['is_admin'] = request.user.is_superuser or (role is not None and role.level >= 5)
        return render(request, 'catalog-model-detail.html', ctx)
