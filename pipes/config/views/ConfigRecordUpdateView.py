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
from pipes.catalog.models import CatalogEntry
from pipes.config.models import ConfigRecord
from pipes.config.parser import parse_config_content
from pipes.config.views.ConfigRecordListView import _section_from_request
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.family.utils import get_validator_class


VALID_FORMATS = ('TOML', 'JSON', 'YAML')


def _update_url(section, pk):
    name = 'catalog_config_record_update' if section == 'catalog' else 'myspace_config_record_update'
    return reverse(name, kwargs={'pk': pk})


def _resolve_context_kind(request, record):
    """Resolve the intake kind from (in priority order):
    1. record.context_kind (stored at create time — trusted, no re-validation needed)
    2. POST hidden input 'context_kind' or GET ?kind= param (validated against FamilyKind)
    Falls back to 'project' if absent or unrecognised.
    """
    # Trust context_kind stored on the record — it was set by our own code at create time.
    if record.context_kind:
        return record.context_kind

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


class ConfigRecordUpdateView(LoginRequiredMixin, View):

    def get(self, request, pk, *args, **kwargs):
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, record, min_level=1):
            return HttpResponseForbidden('You do not have permission to view this config record.')
        section = _section_from_request(request)
        context_kind = _resolve_context_kind(request, record)
        anchor_entity = record.anchor if (context_kind != 'project' and record.anchor) else None
        ctx = {
            'record': record,
            'section': section,
            'name': record.name,
            'fmt': record.format,
            'content': record.data or '',
            'right_sidebar_expanded': True,
            'context_kind': context_kind,
            'anchor_entity': anchor_entity,
        }
        if record.status == ConfigRecord.Status.SUBMITTED:
            ctx['linked_entity'] = record.entities.filter(kind='project').first()
        ctx.update(collaborators_context(request, record,
            add_url_name='config_record_access_group_add',
            revoke_url_name='config_record_access_group_revoke',
        ))
        return render(request, 'config-record-update.html', ctx)

    def post(self, request, pk, *args, **kwargs):
        record = get_object_or_404(ConfigRecord, pk=pk)
        action = request.POST.get('action', 'save')
        if action == 'submit':
            required_level = 3
        else:
            required_level = 2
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

        ctx = {
            'record': record,
            'section': section,
            'name': name,
            'fmt': fmt,
            'content': content,
            'right_sidebar_expanded': True,
            'context_kind': context_kind,
            'anchor_entity': anchor_entity,
        }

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
                    elif context_kind == 'model_run' and anchor_entity:
                        validator_context['model'] = anchor_entity.current_version.metadata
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
                    messages.success(request, f'"{name}" ({fmt}) saved and validated successfully. Ready to submit.')
                    return redirect(_update_url(section, record.pk))
                else:
                    if validation_errors:
                        ctx['errors'] = validation_errors
                    else:
                        messages.warning(request, f'"{name}" saved as draft — validation did not pass.')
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
        elif context_kind == 'model_run' and anchor_entity:
            validator_context['model'] = anchor_entity.current_version.metadata
        ValidatorClass = get_validator_class(family)
        validator = ValidatorClass(data, kind=context_kind, context=validator_context)
        if not validator.validate():
            ctx['errors'] = [f'[{fmt}] {e}' for e in validator.errors]
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)

        if record.status not in (ConfigRecord.Status.VALIDATED, ConfigRecord.Status.SUBMITTED):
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
                        CatalogEntry.objects.create(
                            entity=project_entity,
                            entity_version=EntityVersion.objects.get(entity=project_entity, is_current=True),
                            catalog_version=1,
                            published_by=request.user,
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
                            label='has_run', created_by=request.user,
                        )

                    record.status = ConfigRecord.Status.SUBMITTED
                    record.save(update_fields=['status'])

                    # Walk up: model → project_run → project for redirect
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

        else:
            ctx['errors'] = ['Cannot submit: no parent entity context found. Please re-open this config from the project run listing page.']
            ctx.update(collaborators_context(request, record,
                add_url_name='config_record_access_group_add',
                revoke_url_name='config_record_access_group_revoke',
            ))
            return render(request, 'config-record-update.html', ctx)
