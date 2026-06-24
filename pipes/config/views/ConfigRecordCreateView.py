from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import IntegrityError
from django.shortcuts import render, redirect
from django.urls import reverse
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.config.models import ConfigRecord
from pipes.config.views.ConfigRecordListView import _section_from_request
from pipes.domain.models import Entity
from pipes.family.models import FamilyKind


VALID_FORMATS = ('TOML', 'JSON', 'YAML')


def _resolve_intake_context(request):
    """
    Read anchor/kind GET params and return (anchor_entity, context_kind) or (None, None)
    if params are absent, invalid, or the user lacks access to the anchor entity.
    """
    try:
        anchor_pk = int(request.GET.get('anchor', ''))
        kind = request.GET.get('kind', '').strip()
    except (ValueError, TypeError):
        return None, None

    if not kind:
        return None, None

    active_family = request.session.get('active_family', 'default')
    if not FamilyKind.objects.filter(family=active_family, kind=kind).exists():
        return None, None

    try:
        anchor_entity = Entity.objects.get(pk=anchor_pk)
    except Entity.DoesNotExist:
        return None, None

    if not request.user.is_superuser:
        from pipes.domain.utils import upstream
        # Check access on the anchor entity itself or any ancestor (e.g. the parent project)
        accessible = user_has_role_on_object(request.user, anchor_entity, min_level=1)
        if not accessible:
            for ancestor in upstream(anchor_entity):
                if user_has_role_on_object(request.user, ancestor, min_level=1):
                    accessible = True
                    break
        if not accessible:
            return None, None

    return anchor_entity, kind


class ConfigRecordCreateView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        section = _section_from_request(request)
        anchor_entity, context_kind = _resolve_intake_context(request)
        # For anchorless kinds (e.g. catalog_model, catalog_dataset), pass kind directly.
        if not context_kind:
            context_kind = request.GET.get('kind', '').strip() or None
        # Build ancestor breadcrumb by walking up the canonical kind hierarchy only.
        # Uses specific relationship labels to avoid following handoff edges between siblings.
        anchor_ancestors = []
        if anchor_entity:
            from pipes.domain.models import EntityRelationship
            # Map: child kind → (parent label on relationship, parent kind)
            parent_edge = {
                'model_run': ('performs', 'model'),
                'model':     ('requires', 'project_run'),
                'dataset':   ('produced', 'model_run'),
                'task':      ('used', 'dataset'),
                'project_run': ('runs', 'project'),
            }
            chain = []
            current = anchor_entity
            for _ in range(10):  # max depth guard
                edge = parent_edge.get(current.kind)
                if not edge:
                    break
                rel_label, parent_kind = edge
                rel = EntityRelationship.objects.filter(
                    target=current, label=rel_label
                ).select_related('source').first()
                if not rel:
                    break
                chain.append(rel.source)
                current = rel.source
            chain.reverse()  # root first
            anchor_ancestors = chain
        ctx = {
            'section': section,
            'fmt': 'TOML',
            'anchor_entity': anchor_entity,
            'context_kind': context_kind,
            'anchor_ancestors': anchor_ancestors,
        }
        return render(request, 'config-record-create.html', ctx)

    def post(self, request, *args, **kwargs):
        section = _section_from_request(request)
        name = request.POST.get('name', '').strip()
        fmt = request.POST.get('format', 'TOML').strip().upper()
        content = request.POST.get('content', '').strip()
        anchor_pk = request.POST.get('anchor_pk', '').strip()
        context_kind = request.POST.get('context_kind', '').strip()

        uploaded_file = request.FILES.get('config_file')
        if uploaded_file:
            content = uploaded_file.read().decode('utf-8', errors='replace').strip()
            ext = uploaded_file.name.rsplit('.', 1)[-1].upper()
            if not fmt or fmt not in VALID_FORMATS:
                fmt = {'YML': 'YAML'}.get(ext, ext) if ext in ('TOML', 'JSON', 'YAML', 'YML') else fmt
            if not name:
                name = uploaded_file.name.rsplit('.', 1)[0]

        # Re-resolve anchor context from POST hidden fields
        anchor_entity = None
        if anchor_pk and context_kind:
            try:
                anchor_entity = Entity.objects.get(pk=int(anchor_pk))
                # Use the anchor entity's own family for kind validation
                lookup_family = anchor_entity.family or request.session.get('active_family', 'default')
                if not FamilyKind.objects.filter(family=lookup_family, kind=context_kind).exists():
                    anchor_entity = None
                    context_kind = ''
                elif not request.user.is_superuser:
                    from pipes.domain.utils import upstream
                    accessible = user_has_role_on_object(request.user, anchor_entity, min_level=1)
                    if not accessible:
                        for ancestor in upstream(anchor_entity):
                            if user_has_role_on_object(request.user, ancestor, min_level=1):
                                accessible = True
                                break
                    if not accessible:
                        anchor_entity = None
                        context_kind = ''
            except (ValueError, Entity.DoesNotExist):
                anchor_entity = None
                context_kind = ''

        anchor_ancestors = []
        if anchor_entity:
            from pipes.domain.models import EntityRelationship
            parent_edge = {
                'model_run': ('performs', 'model'),
                'model':     ('requires', 'project_run'),
                'dataset':   ('produced', 'model_run'),
                'task':      ('used', 'dataset'),
                'project_run': ('runs', 'project'),
            }
            chain = []
            current = anchor_entity
            for _ in range(10):
                edge = parent_edge.get(current.kind)
                if not edge:
                    break
                rel_label, _ = edge
                rel = EntityRelationship.objects.filter(
                    target=current, label=rel_label
                ).select_related('source').first()
                if not rel:
                    break
                chain.append(rel.source)
                current = rel.source
            anchor_ancestors = list(reversed(chain))

        ctx = {
            'section': section,
            'name': name,
            'fmt': fmt,
            'content': content,
            'anchor_entity': anchor_entity,
            'context_kind': context_kind,
            'anchor_ancestors': anchor_ancestors,
        }

        if not name:
            ctx['errors'] = ['Name is required.']
            return render(request, 'config-record-create.html', ctx)

        if fmt not in VALID_FORMATS:
            ctx['errors'] = [f"Format must be one of: {', '.join(VALID_FORMATS)}."]
            return render(request, 'config-record-create.html', ctx)

        family = request.session.get('active_family', 'default')
        try:
            record = ConfigRecord.objects.create(
                name=name,
                data=content,
                format=fmt,
                family=family,
                status=ConfigRecord.Status.DRAFT,
                is_catalog=(section == 'catalog'),
                anchor=anchor_entity,
                context_kind=context_kind or None,
                created_by=request.user,
                updated_by=request.user,
            )
        except IntegrityError:
            ctx['errors'] = [f'A config record named "{name}" already exists. Please choose a different name.']
            return render(request, 'config-record-create.html', ctx)

        update_url_name = 'catalog_config_record_update' if section == 'catalog' else 'myspace_config_record_update'
        update_url = reverse(update_url_name, kwargs={'pk': record.pk})
        params = []
        if context_kind:
            params.append(f'kind={context_kind}')
        if anchor_entity:
            params.append(f'anchor={anchor_entity.pk}')
        if params:
            update_url += '?' + '&'.join(params)
        return redirect(update_url)
