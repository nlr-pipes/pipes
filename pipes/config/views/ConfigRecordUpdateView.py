from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db import transaction, IntegrityError
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render, redirect
from django.urls import reverse
from django.views import View

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.access.utils import collaborators_context, user_has_role_on_object
from pipes.catalog.models import CatalogItem
from pipes.config.models import ConfigRecord
from pipes.config.parser import parse_config_content
from pipes.config.views.ConfigRecordListView import _section_from_request
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.family.utils import get_validator_class


VALID_FORMATS = ('TOML', 'JSON', 'YAML')


def _ingest_catalog_items(validator, record, kind, family, user, catalog=None):
    """Create Entity + EntityVersion + CatalogItem for each validated catalog item.

    Returns list of created Entity PKs.
    """
    from pipes.access.models import AccessRole, UserResourceBinding
    from pipes.catalog.models import Catalog
    from django.contrib.contenttypes.models import ContentType

    vd = validator.validated_data
    items = vd['catalog_models'] if kind == 'catalog_model' else vd['catalog_datasets']
    admin_role = AccessRole.objects.filter(name='Admin').first()
    ct_entity = ContentType.objects.get_for_model(Entity)
    entity_pks = []

    # Validate catalog access if provided
    if catalog is not None:
        from pipes.access.utils import user_has_role_on_object
        if not user.is_superuser and not user_has_role_on_object(user, catalog, min_level=3):
            catalog = None  # silently drop — insufficient access

    for instance in items:
        entity = Entity.objects.create(
            family=family, kind=kind, name=instance.name, created_by=user,
        )
        ev = EntityVersion.objects.create(
            entity=entity, version=1, schema_version='v1',
            metadata=instance.model_dump(mode='json'),
            is_current=True, created_by=user,
        )
        item = CatalogItem.objects.create(
            entity=entity, entity_version=ev,
            created_by=user,
        )
        if admin_role:
            UserResourceBinding.objects.get_or_create(
                user=user, content_type=ct_entity, object_id=entity.pk,
                defaults={'role': admin_role},
            )
        if catalog is not None:
            # .add() triggers seed_curation_item_on_catalog_items_add
            # (pipes/catalog/signals.py), which creates this item's
            # CatalogCurationItem row — see ADR 0020 §3.
            catalog.items.add(item)
        record.entities.add(entity)
        entity_pks.append(entity.pk)
    return entity_pks


def _update_url(section, pk):
    url_name = {
        'mycatalog_model': 'mycatalog_model_config_record_update',
        'mycatalog_dataset': 'mycatalog_dataset_config_record_update',
    }.get(section, 'myproject_config_record_update')
    return reverse(url_name, kwargs={'pk': pk})


def _list_url(section):
    url_name = {
        'mycatalog_model': 'mycatalog_model_list',
        'mycatalog_dataset': 'mycatalog_dataset_list',
    }.get(section, 'myproject_config_record_list')
    return reverse(url_name)


def _delete_url(section, pk):
    url_name = {
        'mycatalog_model': 'mycatalog_model_config_record_delete',
        'mycatalog_dataset': 'mycatalog_dataset_config_record_delete',
    }.get(section, 'myproject_config_record_delete')
    return reverse(url_name, kwargs={'pk': pk})


def _resolve_context_kind(request, record):
    """Resolve the intake kind from (in priority order):
    1. record.context_kind (stored at create time — trusted, no re-validation needed)
    2. Inferred from record.anchor.kind when context_kind is null (legacy records)
    3. POST hidden input 'context_kind' or GET ?kind= param (validated against FamilyKind)
    Falls back to 'project' if absent or unrecognised.
    """
    # Trust context_kind stored on the record — it was set by our own code at create time.
    if record.context_kind:
        return record.context_kind

    # Infer from anchor for legacy records created before context_kind field existed.
    # anchor.kind tells us what we're appending to (e.g. 'model' → we're adding 'model_run').
    if record.anchor:
        anchor_to_child = {
            'project': 'project_run',
            'project_run': 'model',
            'model': 'model_run',
            'model_run': 'dataset',
            'dataset': 'task',
        }
        inferred = anchor_to_child.get(record.anchor.kind)
        if inferred:
            return inferred

    kind = (
        request.POST.get('context_kind', '').strip()
        or request.GET.get('kind', '').strip()
    )
    if not kind or kind == 'project':
        return 'project'
    active_family = request.session.get('active_family', 'default')
    from pipes.family.models import FamilyKind
    if FamilyKind.objects.filter(family=record.family or active_family, kind=kind).exists():
        return kind
    return 'project'


def _anchor_ancestors(anchor_entity):
    """Walk up the canonical kind hierarchy and return ancestors root-first."""
    if not anchor_entity:
        return []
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
    chain.reverse()
    return chain


class ConfigRecordUpdateView(LoginRequiredMixin, View):

    def get(self, request, pk, *args, **kwargs):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, record, min_level=1):
            return HttpResponseForbidden('You do not have permission to view this config record.')
        section = _section_from_request(request)
        context_kind = _resolve_context_kind(request, record)
        anchor_entity = record.anchor if (context_kind != 'project' and record.anchor) else None
        is_contributor = request.user.is_superuser or user_has_role_on_object(request.user, record, min_level=2)
        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, record, min_level=5)
        ctx = {
            'record': record,
            'section': section,
            'name': record.name,
            'fmt': record.format,
            'anchor_ancestors': _anchor_ancestors(anchor_entity),
            'content': record.data or '',
            'right_sidebar_expanded': True,
            'context_kind': context_kind,
            'anchor_entity': anchor_entity,
            'is_contributor': is_contributor,
            'is_admin': is_admin,
            'list_url': _list_url(section),
            'delete_url': _delete_url(section, record.pk),
        }
        if record.status == ConfigRecord.Status.SUBMITTED:
            ctx['linked_entity'] = record.entities.filter(kind='project').first()
        ctx.update(collaborators_context(request, record,
            add_url_name='config_record_access_group_add',
            revoke_url_name='config_record_access_group_revoke',
        ))
        from pipes.config.views.ConfigCommentAddView import _comments_context
        ctx.update(_comments_context(record, request.user))
        return render(request, 'config-record-update.html', ctx)

    def post(self, request, pk, *args, **kwargs):
        record = get_object_or_404(ConfigRecord, pk=pk)
        action = request.POST.get('action', 'validate')
        required_level = 2  # Contributor can save and submit
        if not request.user.is_superuser and not user_has_role_on_object(request.user, record, min_level=required_level):
            return HttpResponseForbidden('You do not have permission to edit this config record.')
        section = _section_from_request(request)
        context_kind = _resolve_context_kind(request, record)
        anchor_entity = record.anchor if (context_kind != 'project' and record.anchor) else None
        name = request.POST.get('name', '').strip()
        fmt = request.POST.get('format', 'TOML').strip().upper()
        content = request.POST.get('content', '').strip()

        uploaded_file = request.FILES.get('config_file')
        if uploaded_file:
            content = uploaded_file.read().decode('utf-8', errors='replace').strip()
            ext = uploaded_file.name.rsplit('.', 1)[-1].upper()
            if not fmt or fmt not in VALID_FORMATS:
                fmt = {'YML': 'YAML'}.get(ext, ext) if ext in ('TOML', 'JSON', 'YAML', 'YML') else fmt

        is_contributor = request.user.is_superuser or user_has_role_on_object(request.user, record, min_level=2)
        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, record, min_level=5)
        from pipes.config.views.ConfigCommentAddView import _comments_context
        ctx = {
            'record': record,
            'section': section,
            'name': name,
            'anchor_ancestors': _anchor_ancestors(anchor_entity),
            'fmt': fmt,
            'content': content,
            'right_sidebar_expanded': True,
            'context_kind': context_kind,
            'anchor_entity': anchor_entity,
            'is_contributor': is_contributor,
            'is_admin': is_admin,
            'list_url': _list_url(section),
            'delete_url': _delete_url(section, record.pk),
        }
        ctx.update(_comments_context(record, request.user))

        if not name:
            ctx['errors'] = ['Name is required.']
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)

        if fmt not in VALID_FORMATS:
            ctx['errors'] = [f"Format must be one of: {', '.join(VALID_FORMATS)}."]
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)

        if action == 'save':
            try:
                with transaction.atomic():
                    content_changed = (content != (record.data or '')) or (fmt != record.format)
                    record.name = name
                    record.data = content
                    record.format = fmt
                    if content_changed:
                        record.status = ConfigRecord.Status.DRAFT
                    record.updated_by = request.user
                    record.save(update_fields=['name', 'data', 'format', 'status', 'updated_by', 'updated_at'])
                messages.success(request, f'"{name}" saved.')
                return redirect(_update_url(section, record.pk))
            except IntegrityError:
                ctx['errors'] = [f'A config record named "{name}" already exists.']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)
            except Exception as e:
                ctx['errors'] = [f'Unexpected error: {str(e)}']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)

        if action == 'validate':
            new_status = ConfigRecord.Status.DRAFT
            parse_errors = []
            validator = None
            if content:
                data, parse_errors = parse_config_content(content, fmt)
                if not parse_errors:
                    if 'type' not in data:
                        data['type'] = 'project'
                    family = record.family or 'default'
                    validator_context = {}
                    if context_kind == 'project_run' and anchor_entity:
                        validator_context['project'] = anchor_entity.current_version.metadata
                    elif context_kind == 'model' and anchor_entity:
                        validator_context['project_run'] = anchor_entity.current_version.metadata
                    elif context_kind == 'model_run' and anchor_entity:
                        validator_context['model'] = anchor_entity.current_version.metadata
                    elif context_kind == 'dataset' and anchor_entity:
                        validator_context['model_run'] = anchor_entity.current_version.metadata
                    elif context_kind == 'task' and anchor_entity:
                        validator_context['dataset'] = anchor_entity.current_version.metadata
                    ValidatorClass = get_validator_class(family)
                    validator = ValidatorClass(data, kind=context_kind, context=validator_context)
                    if validator.validate():
                        new_status = ConfigRecord.Status.VALIDATED

            validation_errors = []
            if content:
                if parse_errors:
                    ctx['errors'] = [f'[{fmt}] {e}' for e in parse_errors]
                    ctx.update(collaborators_context(request, record,
                        add_url_name='config_record_access_group_add',
                        revoke_url_name='config_record_access_group_revoke',
                    ))
                    return render(request, 'config-record-update.html', ctx)
                elif validator and validator.errors:
                    validation_errors = [f'[{fmt}] {e}' for e in validator.errors]

            try:
                with transaction.atomic():
                    record.name = name
                    record.data = content
                    record.format = fmt
                    record.status = new_status
                    record.updated_by = request.user
                    record.save(update_fields=['name', 'data', 'format', 'status', 'updated_by', 'updated_at'])

                if new_status == ConfigRecord.Status.VALIDATED:
                    messages.success(request, f'"{name}" ({fmt}) validated successfully. Ready to submit.')
                    return redirect(_update_url(section, record.pk))
                else:
                    if validation_errors:
                        ctx['errors'] = validation_errors
                    else:
                        messages.warning(request, f'"{name}" — validation did not pass.')
                    ctx['record'] = record
                    ctx.update(collaborators_context(request, record,
                        add_url_name='config_record_access_group_add',
                        revoke_url_name='config_record_access_group_revoke',
                    ))
                    return render(request, 'config-record-update.html', ctx)

            except IntegrityError:
                ctx['errors'] = [f'A config record named "{name}" already exists.']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)
            except Exception as e:
                ctx['errors'] = [f'Unexpected error: {str(e)}']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)

        # Submit
        if record.status == ConfigRecord.Status.SUBMITTED:
            messages.info(request, f'"{record.name}" has already been submitted.')
            return redirect(_update_url(section, record.pk))

        if not content:
            ctx['errors'] = ['Configuration content is required.']
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)

        data, parse_errors = parse_config_content(content, fmt)
        if parse_errors:
            ctx['errors'] = [f'[{fmt}] {e}' for e in parse_errors]
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)

        if 'type' not in data:
            data['type'] = 'project'

        family = record.family or 'default'
        validator_context = {}
        if context_kind == 'project_run' and anchor_entity:
            validator_context['project'] = anchor_entity.current_version.metadata
        elif context_kind == 'model' and anchor_entity:
            validator_context['project_run'] = anchor_entity.current_version.metadata
        elif context_kind == 'model_run' and anchor_entity:
            validator_context['model'] = anchor_entity.current_version.metadata
        elif context_kind == 'dataset' and anchor_entity:
            validator_context['model_run'] = anchor_entity.current_version.metadata
        elif context_kind == 'task' and anchor_entity:
            validator_context['dataset'] = anchor_entity.current_version.metadata
        ValidatorClass = get_validator_class(family)
        validator = ValidatorClass(data, kind=context_kind, context=validator_context)
        if not validator.validate():
            ctx['errors'] = [f'[{fmt}] {e}' for e in validator.errors]
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)

        if record.status != ConfigRecord.Status.VALIDATED:
            ctx['errors'] = ['Please save and validate the config before submitting.']
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)

        if context_kind == 'project':
            try:
                with transaction.atomic():
                    vd = validator.validated_data

                    def _create_entity(kind, instance):
                        e = Entity.objects.create(
                            family=family, kind=kind, name=instance.name, created_by=request.user,
                        )
                        EntityVersion.objects.create(
                            entity=e, version=1, schema_version='v1',
                            metadata=instance.model_dump(mode='json'),
                            is_current=True, created_by=request.user,
                        )
                        record.entities.add(e)
                        return e

                    def _link(source, label, target):
                        EntityRelationship.objects.create(
                            source=source, target=target, label=label, created_by=request.user,
                        )

                    project_entity = _create_entity('project', vd['project'])
                    admin_role = AccessRole.objects.filter(name='Admin').first()
                    if admin_role:
                        UserResourceBinding.objects.get_or_create(
                            user=request.user,
                            content_type=ContentType.objects.get_for_model(Entity),
                            object_id=project_entity.pk,
                            defaults={'role': admin_role},
                        )

                    run_entities = {}
                    for pr in vd['project_runs']:
                        run_entity = _create_entity('project_run', pr)
                        run_entities[pr.name] = run_entity
                        _link(project_entity, 'runs', run_entity)

                    model_entities = {}
                    for run_instance, model_instance in [
                        (run, m)
                        for run in vd['project_runs']
                        for m in validator._run_models.get(run.name, [])
                    ]:
                        model_entity = _create_entity('model', model_instance)
                        model_entities[(run_instance.name, model_instance.name)] = model_entity
                        _link(run_entities[run_instance.name], 'requires', model_entity)

                    team_entities = {}
                    for t in vd['teams']:
                        team_entity = _create_entity('team', t)
                        team_entities[t.name] = team_entity
                        _link(project_entity, '_contains', team_entity)

                    for (run_name, model_name), model_entity in model_entities.items():
                        model_schema = next((m for m in vd['models'] if m.name == model_name), None)
                        if model_schema and model_schema.modeling_team in team_entities:
                            _link(team_entities[model_schema.modeling_team], 'affiliated', model_entity)

                    for run_instance in vd['project_runs']:
                        run_model_entities = {
                            mn: ent
                            for (rn, mn), ent in model_entities.items()
                            if rn == run_instance.name
                        }
                        for entry in run_instance.topology:
                            from_entity = run_model_entities.get(entry.from_model)
                            to_entity = run_model_entities.get(entry.to_model)
                            if from_entity and to_entity and from_entity.pk != to_entity.pk:
                                rel, created = EntityRelationship.objects.get_or_create(
                                    source=from_entity, target=to_entity, label='handoff',
                                    defaults={
                                        'metadata': {"handoffs": [h.model_dump() for h in entry.handoffs]},
                                        'created_by': request.user,
                                    },
                                )
                                if not created:
                                    existing = rel.metadata.get('handoffs', [])
                                    rel.metadata = {"handoffs": existing + [h.model_dump() for h in entry.handoffs]}
                                    rel.save(update_fields=['metadata'])

                    record.status = ConfigRecord.Status.SUBMITTED
                    record.save(update_fields=['status'])

                    if record.is_catalog:
                        CatalogItem.objects.create(
                            entity=project_entity,
                            entity_version=EntityVersion.objects.get(entity=project_entity, is_current=True),
                            created_by=request.user,
                        )

                    total = 1 + len(vd['project_runs']) + len(vd['models']) + len(vd['teams'])
                    messages.success(request, f'Config submitted and {total} entit{"y" if total == 1 else "ies"} created successfully.')
                    return redirect(reverse('project_overview', kwargs={'pk': project_entity.pk}))

            except IntegrityError:
                ctx['errors'] = [f'A config record named "{name}" already exists.']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)
            except Exception as e:
                ctx['errors'] = [f'Unexpected error: {str(e)}']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)

        elif context_kind == 'project_run' and anchor_entity:
            try:
                with transaction.atomic():
                    vd = validator.validated_data
                    parent_project = anchor_entity

                    def _create_entity(kind, instance):
                        e = Entity.objects.create(
                            family=family, kind=kind, name=instance.name, created_by=request.user,
                        )
                        EntityVersion.objects.create(
                            entity=e, version=1, schema_version='v1',
                            metadata=instance.model_dump(mode='json'),
                            is_current=True, created_by=request.user,
                        )
                        record.entities.add(e)
                        return e

                    def _link(source, label, target):
                        EntityRelationship.objects.create(
                            source=source, target=target, label=label, created_by=request.user,
                        )

                    run_entities = {}
                    for pr in vd['project_runs']:
                        run_entity = _create_entity('project_run', pr)
                        run_entities[pr.name] = run_entity
                        _link(parent_project, 'runs', run_entity)

                    run_model_entities = {}
                    for run_instance in vd['project_runs']:
                        for model_instance in validator._run_models.get(run_instance.name, []):
                            model_entity = _create_entity('model', model_instance)
                            run_model_entities[(run_instance.name, model_instance.name)] = model_entity
                            _link(run_entities[run_instance.name], 'requires', model_entity)

                    for run_instance in vd['project_runs']:
                        for entry in run_instance.topology:
                            from_entity = run_model_entities.get((run_instance.name, entry.from_model))
                            to_entity = run_model_entities.get((run_instance.name, entry.to_model))
                            if from_entity and to_entity and from_entity.pk != to_entity.pk:
                                EntityRelationship.objects.get_or_create(
                                    source=from_entity, target=to_entity, label='handoff',
                                    defaults={
                                        'metadata': {"handoffs": [h.model_dump() for h in entry.handoffs]},
                                        'created_by': request.user,
                                    },
                                )

                    record.status = ConfigRecord.Status.SUBMITTED
                    record.save(update_fields=['status'])

                    total = len(vd['project_runs']) + len(run_model_entities)
                    messages.success(request, f'Config submitted and {total} entit{"y" if total == 1 else "ies"} created.')
                    return redirect(reverse('project_run_list', kwargs={'pk': parent_project.pk}))

            except IntegrityError:
                ctx['errors'] = [f'A config record named "{name}" already exists.']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)
            except Exception as e:
                ctx['errors'] = [f'Unexpected error: {str(e)}']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)

        elif context_kind == 'model' and anchor_entity:
            try:
                with transaction.atomic():
                    vd = validator.validated_data
                    parent_run = anchor_entity

                    def _create_entity(kind, instance):
                        e = Entity.objects.create(
                            family=family, kind=kind, name=instance.name, created_by=request.user,
                        )
                        EntityVersion.objects.create(
                            entity=e, version=1, schema_version='v1',
                            metadata=instance.model_dump(mode='json'),
                            is_current=True, created_by=request.user,
                        )
                        record.entities.add(e)
                        return e

                    model_entities = []
                    for m in vd['models']:
                        model_entity = _create_entity('model', m)
                        model_entities.append(model_entity)
                        EntityRelationship.objects.create(
                            source=parent_run, target=model_entity,
                            label='requires', created_by=request.user,
                        )

                    record.status = ConfigRecord.Status.SUBMITTED
                    record.save(update_fields=['status'])

                    # Walk up to project for redirect
                    proj_rel = EntityRelationship.objects.filter(
                        target=parent_run, label='runs',
                    ).select_related('source').first()
                    project_pk = proj_rel.source.pk if proj_rel else None

                    total = len(model_entities)
                    messages.success(request, f'Config submitted and {total} model entit{"y" if total == 1 else "ies"} created.')

                    if project_pk:
                        return redirect(reverse('project_model_list', kwargs={'pk': project_pk}))
                    return redirect(reverse('project_list'))

            except IntegrityError:
                ctx['errors'] = [f'A config record named "{name}" already exists.']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)
            except Exception as e:
                ctx['errors'] = [f'Unexpected error: {str(e)}']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)

        elif context_kind == 'model_run' and anchor_entity:
            try:
                with transaction.atomic():
                    vd = validator.validated_data
                    anchor_model = anchor_entity

                    def _create_entity(kind, instance):
                        e = Entity.objects.create(
                            family=family, kind=kind, name=instance.name, created_by=request.user,
                        )
                        EntityVersion.objects.create(
                            entity=e, version=1, schema_version='v1',
                            metadata=instance.model_dump(mode='json'),
                            is_current=True, created_by=request.user,
                        )
                        record.entities.add(e)
                        return e

                    model_run_entities = []
                    for mr in vd['model_runs']:
                        mr_entity = _create_entity('model_run', mr)
                        model_run_entities.append(mr_entity)
                        EntityRelationship.objects.create(
                            source=anchor_model, target=mr_entity,
                            label='performs', created_by=request.user,
                        )

                    record.status = ConfigRecord.Status.SUBMITTED
                    record.save(update_fields=['status'])

                    # Walk up: model → project_run (via requires) → project (via runs)
                    run_rel = EntityRelationship.objects.filter(
                        target=anchor_model, label='requires',
                    ).select_related('source').first()
                    project_rel = EntityRelationship.objects.filter(
                        target=run_rel.source, label='runs',
                    ).select_related('source').first() if run_rel else None
                    project_pk = project_rel.source.pk if project_rel else None

                    total = len(model_run_entities)
                    messages.success(request, f'Config submitted and {total} model run entit{"y" if total == 1 else "ies"} created.')

                    if project_pk:
                        return redirect(reverse('project_model_detail', kwargs={
                            'project_pk': project_pk,
                            'model_pk': anchor_model.pk,
                        }))
                    return redirect(reverse('project_list'))

            except IntegrityError:
                ctx['errors'] = [f'A config record named "{name}" already exists.']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)
            except Exception as e:
                ctx['errors'] = [f'Unexpected error: {str(e)}']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)

        elif context_kind == 'dataset' and anchor_entity:
            try:
                with transaction.atomic():
                    vd = validator.validated_data
                    anchor_model_run = anchor_entity
                    # Use anchor's family so dataset entities match the project's family
                    entity_family = anchor_model_run.family or family

                    def _create_entity(kind, instance):
                        e = Entity.objects.create(
                            family=entity_family, kind=kind, name=instance.name, created_by=request.user,
                        )
                        EntityVersion.objects.create(
                            entity=e, version=1, schema_version='v1',
                            metadata=instance.model_dump(mode='json'),
                            is_current=True, created_by=request.user,
                        )
                        record.entities.add(e)
                        return e

                    dataset_entities = []
                    for ds in vd['datasets']:
                        ds_entity = _create_entity('dataset', ds)
                        dataset_entities.append(ds_entity)
                        EntityRelationship.objects.create(
                            source=anchor_model_run, target=ds_entity,
                            label='produced', created_by=request.user,
                        )

                    record.status = ConfigRecord.Status.SUBMITTED
                    record.save(update_fields=['status'])

                    # Walk up: model_run → model (performs) → project_run (requires) → project (runs)
                    model_rel = EntityRelationship.objects.filter(
                        target=anchor_model_run, label='performs',
                    ).select_related('source').first()
                    run_rel = EntityRelationship.objects.filter(
                        target=model_rel.source, label='requires',
                    ).select_related('source').first() if model_rel else None
                    proj_rel = EntityRelationship.objects.filter(
                        target=run_rel.source, label='runs',
                    ).select_related('source').first() if run_rel else None
                    project_pk = proj_rel.source.pk if proj_rel else None
                    model_pk = model_rel.source.pk if model_rel else None

                    total = len(dataset_entities)
                    messages.success(request, f'Config submitted and {total} dataset entit{"y" if total == 1 else "ies"} created.')

                    if project_pk and model_pk:
                        return redirect(reverse('project_model_detail', kwargs={
                            'project_pk': project_pk,
                            'model_pk': model_pk,
                        }))
                    return redirect(reverse('project_list'))

            except IntegrityError:
                ctx['errors'] = [f'A config record named "{name}" already exists.']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)
            except Exception as e:
                ctx['errors'] = [f'Unexpected error: {str(e)}']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)

        elif context_kind == 'task' and anchor_entity:
            try:
                with transaction.atomic():
                    vd = validator.validated_data
                    anchor_dataset = anchor_entity
                    entity_family = anchor_dataset.family or family

                    def _create_entity(kind, instance):
                        e = Entity.objects.create(
                            family=entity_family, kind=kind, name=instance.name, created_by=request.user,
                        )
                        EntityVersion.objects.create(
                            entity=e, version=1, schema_version='v1',
                            metadata=instance.model_dump(mode='json'),
                            is_current=True, created_by=request.user,
                        )
                        record.entities.add(e)
                        return e

                    task_entities = []
                    for t in vd['tasks']:
                        t_entity = _create_entity('task', t)
                        task_entities.append(t_entity)
                        EntityRelationship.objects.create(
                            source=anchor_dataset, target=t_entity,
                            label='used', created_by=request.user,
                        )

                    record.status = ConfigRecord.Status.SUBMITTED
                    record.save(update_fields=['status'])

                    # Walk up: dataset → model_run (produced) → model (performs) → project_run (requires) → project (runs)
                    mr_rel = EntityRelationship.objects.filter(
                        target=anchor_dataset, label='produced',
                    ).select_related('source').first()
                    model_rel = EntityRelationship.objects.filter(
                        target=mr_rel.source, label='performs',
                    ).select_related('source').first() if mr_rel else None
                    run_rel = EntityRelationship.objects.filter(
                        target=model_rel.source, label='requires',
                    ).select_related('source').first() if model_rel else None
                    proj_rel = EntityRelationship.objects.filter(
                        target=run_rel.source, label='runs',
                    ).select_related('source').first() if run_rel else None
                    project_pk = proj_rel.source.pk if proj_rel else None
                    model_pk = model_rel.source.pk if model_rel else None
                    model_run_pk = mr_rel.source.pk if mr_rel else None

                    total = len(task_entities)
                    messages.success(request, f'Config submitted and {total} task entit{"y" if total == 1 else "ies"} created.')

                    if project_pk and model_pk and model_run_pk:
                        return redirect(reverse('project_task_list', kwargs={'pk': project_pk}))
                    return redirect(reverse('project_list'))

            except IntegrityError:
                ctx['errors'] = [f'A config record named "{name}" already exists.']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)
            except Exception as e:
                ctx['errors'] = [f'Unexpected error: {str(e)}']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)

        elif context_kind in ('catalog_model', 'catalog_dataset'):
            try:
                with transaction.atomic():
                    # Resolve optional catalog target
                    catalog = None
                    catalog_pk = request.POST.get('catalog', '').strip()
                    if catalog_pk:
                        from pipes.catalog.models import Catalog
                        try:
                            catalog = Catalog.objects.get(pk=int(catalog_pk))
                        except (Catalog.DoesNotExist, ValueError):
                            catalog = None

                    entity_pks = _ingest_catalog_items(validator, record, context_kind, family, request.user, catalog=catalog)
                    record.status = ConfigRecord.Status.SUBMITTED
                    record.save(update_fields=['status'])

                total = len(entity_pks)
                kind_label = 'model' if context_kind == 'catalog_model' else 'dataset'
                messages.success(request, f'Config submitted and {total} catalog {kind_label}{"" if total == 1 else "s"} published.')
                list_url_name = 'mycatalog_model_list' if context_kind == 'catalog_model' else 'mycatalog_dataset_list'
                return redirect(reverse(list_url_name))

            except IntegrityError:
                ctx['errors'] = [f'A catalog item with that name already exists.']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)
            except Exception as e:
                ctx['errors'] = [f'Unexpected error: {str(e)}']
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
                return render(request, 'config-record-update.html', ctx)

        else:
            ctx['errors'] = ['Cannot submit: no parent entity context found. Please re-open this config from the project run listing page.']
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)
