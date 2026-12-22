from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View

from pipes.access.utils import collaborators_context, user_has_role_on_object
from pipes.catalog.helpers.logo import current_master_logo
from pipes.catalog.helpers.utils import build_catalog_item_record_info, get_submittable_catalogs
from pipes.catalog.helpers.visibility import (
    archived_items, catalog_chips, user_can_edit_master, user_can_see_master,
)
from pipes.catalog.models import Catalog, CatalogItem, CatalogItemStatus, CatalogUngroupedScope
from pipes.domain.models import Entity
from pipes.family.helpers.metadata_display import build_metadata_sections, build_team_contact_sections
from pipes.family.utils import get_catalog_schema_class, get_kind_label
from pipes.notification.helpers.addresses import unique_addresses
from pipes.notification.helpers.curators import curators_for_resource
from pipes.notification.helpers.item_contacts import item_contacts
from pipes.notification.helpers.plan import CHOOSE, recipient_mode

URL_NAMES = {
    'catalog_model': ('mycatalog_model_list', 'mycatalog_model_master_edit',
                      'mycatalog_model_master_delete', 'mycatalog_model_config_record_update',
                      'mycatalog_model_detail'),
    'catalog_dataset': ('mycatalog_dataset_list', 'mycatalog_dataset_master_edit',
                        'mycatalog_dataset_master_delete', 'mycatalog_dataset_config_record_update',
                        'mycatalog_dataset_detail'),
}

LOGO_URL_NAMES = {
    'catalog_model': 'mycatalog_model_master_logo',
    'catalog_dataset': 'mycatalog_dataset_master_logo',
}

SUBMIT_URL_NAMES = {
    'catalog_model': 'mycatalog_model_master_submit',
    'catalog_dataset': 'mycatalog_dataset_master_submit',
}


def master_chips(entity, user):
    """`catalog_chips` plus each catalog's archived rows for this entity that
    the viewer may see (ADR 0029 §9: the Versions table shows Archived),
    newest update first."""
    chips = catalog_chips(entity, user)
    archived_catalog_ids = (
        CatalogItem.objects.filter(entity=entity, archived=True)
        .values_list('catalog_id', flat=True).distinct())
    for catalog in Catalog.objects.filter(pk__in=archived_catalog_ids):
        for it in archived_items(user, catalog).filter(entity=entity):
            chips.append({
                'item_id': it.pk,
                'catalog_id': it.catalog_id,
                'catalog_name': catalog.name,
                'status': it.status,
                'status_label': CatalogItemStatus(it.status).label,
                'approved_public': it.approved_public,
                'archived': True,
                'has_pending_update': False,
                'version_name': it.version_name,
                'updated_at': it.updated_at,
            })
    chips.sort(key=lambda c: (c['catalog_name'], c['item_id']))
    chips.sort(key=lambda c: c['updated_at'], reverse=True)
    return chips


class CatalogMasterDetailView(LoginRequiredMixin, View):
    """Master page (ADR 0029 §9). Entity-bound users see the content; everyone
    who can see at least one copy sees the name and the Versions table.
    Login is required: a master is never reached anonymously."""

    def get(self, request, entity_pk, kind, *args, **kwargs):
        user = request.user
        entity = get_object_or_404(Entity, pk=entity_pk, kind=kind)
        can_see_content = user_can_see_master(user, entity)
        chips = master_chips(entity, user)
        if not can_see_content and not chips:
            raise Http404

        list_url_name, edit_name, delete_name, config_name, detail_name = URL_NAMES[kind]
        for chip in chips:
            chip['url'] = reverse(detail_name, kwargs={'pk': chip['item_id']})
        version = entity.current_version
        meta = (version.metadata if version is not None else {}) or {}
        can_edit = user_can_edit_master(user, entity)
        if can_edit:
            submit_url = reverse(SUBMIT_URL_NAMES[kind], kwargs={'entity_pk': entity.pk})
            eligible_catalogs = get_submittable_catalogs(user).exclude(
                pk__in=CatalogItem.objects.filter(entity=entity).values('catalog_id')
            ).order_by('name')
            # Keyed by string pk (JSON object keys are always strings), read by the
            # Submit to Catalog modal's JS to repopulate the group <select> when the
            # chosen catalog changes — a group belongs to exactly one catalog.
            catalog_groups = {
                str(catalog.pk): [{'pk': g.pk, 'name': g.name} for g in catalog.groups.all()]
                for catalog in eligible_catalogs
            }
            publish_catalogs = [
                {'pk': c.pk, 'name': c.name, 'is_public': c.is_public,
                 'description': c.description,
                 'groups': catalog_groups[str(c.pk)]}
                for c in eligible_catalogs
            ]
            if user.is_superuser:
                _add_curators(publish_catalogs, eligible_catalogs, user)
        else:
            submit_url = None
            eligible_catalogs = Catalog.objects.none()
            catalog_groups = {}
            publish_catalogs = []
        ctx = {
            'entity': entity,
            'kind': kind,
            'master_version': version,
            'chips': chips,
            'can_see_content': can_see_content,
            'can_edit': can_edit,
            'master_retired': not entity.is_active,
            'list_url_name': list_url_name,
            'kind_label': get_kind_label(entity.family, kind),
            'kind_label_plural': get_kind_label(entity.family, kind, plural=True),
            'display_name': (meta.get('display_name') or meta.get('name') or entity.name)
            if can_see_content else entity.name,
            'edit_url': reverse(edit_name, kwargs={'entity_pk': entity.pk}),
            'delete_url': reverse(delete_name, kwargs={'entity_pk': entity.pk}),
            'submit_url': submit_url,
            'eligible_catalogs': eligible_catalogs,
            'catalog_groups': catalog_groups,
            'publish_catalogs': publish_catalogs,
            'choose_recipients': recipient_mode(user) == CHOOSE,
            'confirmation_recipients': _confirmation_recipients(user, meta) if user.is_superuser else None,
            'logo_post_url': reverse(LOGO_URL_NAMES[kind], kwargs={'entity_pk': entity.pk}),
        }
        if can_see_content:
            schema_class = get_catalog_schema_class(entity.family, kind)
            ctx['meta'] = meta
            ctx['master_logo'] = current_master_logo(entity)
            ctx['can_edit_logo'] = can_edit
            ctx['sections'] = build_metadata_sections(meta, schema_class)
            ctx['team_contact_sections'] = build_team_contact_sections(meta, schema_class)
            # A retired master has nothing left to delete; its copies keep it.
            ctx['can_delete'] = entity.is_active and (
                user.is_superuser or _is_entity_admin(user, entity))
            # Every copy counts (archived, or in a catalog this viewer can't
            # see): the dialog must say Delete retires rather than deletes.
            ctx['has_copies'] = CatalogItem.objects.filter(entity=entity).exists()
            ctx.update(collaborators_context(
                request, entity,
                add_url_name='entity_access_group_add',
                revoke_url_name='entity_access_group_revoke',
            ))
            ctx['record_info'] = build_catalog_item_record_info(
                entity, entity.configs.filter(context_kind=kind).order_by('-created_at'),
                config_url_name=config_name, user=user)
        return render(request, 'catalog-master-detail.html', ctx)


def _is_entity_admin(user, entity):
    return user_has_role_on_object(user, entity, min_level=5)


def _curator_rows(resource, exclude_email):
    """The active curators bound to `resource`, as JSON-ready rows (submitter left out)."""
    return [
        {'name': u.get_full_name() or u.get_username(), 'email': u.email.strip().lower()}
        for u in curators_for_resource(resource)
        if u.email and u.email.strip().lower() != exclude_email
    ]


def _add_curators(publish_catalogs, eligible_catalogs, user):
    """Superuser only: who the curation request would go to, per catalog, group and the
    ungrouped scope, for the Publish to Catalog modal's curator section (ADR 0044)."""
    me = (user.email or '').strip().lower()
    catalogs = {c.pk: c for c in eligible_catalogs}
    for row in publish_catalogs:
        catalog = catalogs[row['pk']]
        row['curators'] = _curator_rows(catalog, me)
        scope = CatalogUngroupedScope.objects.filter(catalog=catalog).first()
        row['ungrouped_curators'] = _curator_rows(scope, me) if scope else []
        groups = {g.pk: g for g in catalog.groups.all()}
        for g in row['groups']:
            g['curators'] = _curator_rows(groups[g['pk']], me)


def _confirmation_recipients(user, meta):
    """Superuser controls: who the submission confirmation goes to (submitter) and is Cc'd to (contacts)."""
    submitter = unique_addresses([user.email or ''])
    return {
        'submitter': submitter,
        'contacts': unique_addresses(item_contacts(meta), exclude=submitter),
    }
