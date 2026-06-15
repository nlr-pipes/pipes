from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.db import transaction, IntegrityError
from django.shortcuts import render, redirect
from django.urls import reverse
from django.views import View

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.access.utils import collaborators_context
from pipes.catalog.models import CatalogEntry
from pipes.config.models import ConfigRecord
from pipes.config.parser import parse_config_content
from pipes.config.views.ConfigRecordListView import _section_from_request
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.family.utils import get_validator_class


VALID_FORMATS = ('TOML', 'JSON', 'YAML')


def _create_url(section, pk=None):
    name = 'catalog_config_record_create' if section == 'catalog' else 'myspace_config_record_create'
    url = reverse(name)
    return f"{url}?id={pk}" if pk else url


def _list_url(section):
    name = 'catalog_config_record_list' if section == 'catalog' else 'myspace_config_record_list'
    return reverse(name)


class ConfigRecordCreateView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        section = _section_from_request(request)
        ctx = {'right_sidebar_expanded': True, 'section': section}
        record_id = request.GET.get('id')
        if record_id:
            try:
                record = ConfigRecord.objects.get(pk=record_id)
                ctx.update({
                    'record': record,
                    'name': record.name,
                    'fmt': record.format,
                    'content': record.data or '',
                })
                if record.status == ConfigRecord.Status.SUBMITTED:
                    ctx['linked_entity'] = record.entities.filter(kind='project').first()
                ctx.update(collaborators_context(request, record,
                    add_url_name='config_record_access_group_add',
                    revoke_url_name='config_record_access_group_revoke',
                ))
            except ConfigRecord.DoesNotExist:
                pass
        return render(request, 'config-record-create.html', ctx)

    def post(self, request, *args, **kwargs):
        section = _section_from_request(request)
        name = request.POST.get('name', '').strip()
        fmt = request.POST.get('format', 'TOML').strip().upper()
        content = request.POST.get('content', '').strip()
        action = request.POST.get('action', 'save')

        # Support file upload — overrides pasted content
        uploaded_file = request.FILES.get('config_file')
        if uploaded_file:
            content = uploaded_file.read().decode('utf-8', errors='replace').strip()
            if not fmt or fmt not in VALID_FORMATS:
                ext = uploaded_file.name.rsplit('.', 1)[-1].upper()
                fmt = {'YML': 'YAML'}.get(ext, ext) if ext in ('TOML', 'JSON', 'YAML', 'YML') else fmt
            if not name:
                name = uploaded_file.name.rsplit('.', 1)[0]

        record_id = request.POST.get('id')
        existing_record = None
        if record_id:
            try:
                existing_record = ConfigRecord.objects.get(pk=record_id)
            except ConfigRecord.DoesNotExist:
                pass

        ctx = {
            'right_sidebar_expanded': True,
            'section': section,
            'name': name,
            'fmt': fmt,
            'content': content,
            'record': existing_record,
        }

        if not name:
            ctx['errors'] = ['Name is required.']
            return render(request, 'config-record-create.html', ctx)

        if fmt not in VALID_FORMATS:
            ctx['errors'] = [f"Format must be one of: {', '.join(VALID_FORMATS)}."]
            return render(request, 'config-record-create.html', ctx)

        # Save & Validate: always save first, then attempt validation to determine status
        if action == 'save':
            # Try to parse and validate — determines final status
            new_status = ConfigRecord.Status.DRAFT
            parse_errors = []
            validator = None
            if content:
                data, parse_errors = parse_config_content(content, fmt)
                if not parse_errors:
                    if 'type' not in data:
                        data['type'] = 'project'
                    family = (existing_record.family if existing_record else None) or 'default'
                    ValidatorClass = get_validator_class(family)
                    validator = ValidatorClass(data, kind='project')
                    if validator.validate():
                        new_status = ConfigRecord.Status.VALIDATED

            # Collect validation errors — if parse failed, don't save
            validation_errors = []
            if content:
                if parse_errors:
                    validation_errors = [f'[{fmt}] {e}' for e in parse_errors]
                    ctx['errors'] = validation_errors
                    return render(request, 'config-record-create.html', ctx)
                elif validator and validator.errors:
                    validation_errors = [f'[{fmt}] {e}' for e in validator.errors]

            try:
                with transaction.atomic():
                    if existing_record:
                        config_record = existing_record
                        config_record.name = name
                        config_record.data = content
                        config_record.format = fmt
                        config_record.status = new_status
                        config_record.updated_by = request.user
                        config_record.save(update_fields=['name', 'data', 'format', 'status', 'updated_by', 'updated_at'])
                    else:
                        config_record = ConfigRecord.objects.create(
                            name=name,
                            data=content,
                            format=fmt,
                            family=family,
                            status=new_status,
                            is_catalog=(section == 'catalog'),
                            created_by=request.user,
                            updated_by=request.user,
                        )

                ctx['record'] = config_record
                if new_status == ConfigRecord.Status.VALIDATED:
                    messages.success(request, f'"{name}" ({fmt}) saved and validated successfully. Ready to submit.')
                    return redirect(_create_url(section, config_record.pk))
                else:
                    if validation_errors:
                        ctx['errors'] = validation_errors
                    else:
                        messages.warning(request, f'"{name}" saved as draft — validation did not pass.')
                    ctx.update(collaborators_context(request, config_record,
                        add_url_name='config_record_access_group_add',
                        revoke_url_name='config_record_access_group_revoke',
                    ))
                    return render(request, 'config-record-create.html', ctx)
            except IntegrityError:
                ctx['errors'] = [f'A config record named "{name}" already exists. Please choose a different name.']
                if existing_record:
                    ctx.update(collaborators_context(request, existing_record,
                        add_url_name='config_record_access_group_add',
                        revoke_url_name='config_record_access_group_revoke',
                    ))
                return render(request, 'config-record-create.html', ctx)
            except Exception as e:
                ctx['errors'] = [f'Unexpected error: {str(e)}']
                if existing_record:
                    ctx.update(collaborators_context(request, existing_record,
                        add_url_name='config_record_access_group_add',
                        revoke_url_name='config_record_access_group_revoke',
                    ))
                return render(request, 'config-record-create.html', ctx)

        if not content:
            ctx['errors'] = ['Configuration content is required.']
            if existing_record:
                ctx.update(collaborators_context(request, existing_record,
                        add_url_name='config_record_access_group_add',
                        revoke_url_name='config_record_access_group_revoke',
                    ))
            return render(request, 'config-record-create.html', ctx)

        # Parse and validate for submit
        data, parse_errors = parse_config_content(content, fmt)
        if parse_errors:
            ctx['errors'] = [f'[{fmt}] {e}' for e in parse_errors]
            return render(request, 'config-record-create.html', ctx)

        if 'type' not in data:
            data['type'] = 'project'

        family = (existing_record.family if existing_record else None) or 'default'
        ValidatorClass = get_validator_class(family)
        validator = ValidatorClass(data, kind='project')
        if not validator.validate():
            ctx['errors'] = [f'[{fmt}] {e}' for e in validator.errors]
            if existing_record:
                ctx.update(collaborators_context(request, existing_record,
                        add_url_name='config_record_access_group_add',
                        revoke_url_name='config_record_access_group_revoke',
                    ))
            return render(request, 'config-record-create.html', ctx)

        if action == 'submit' and existing_record and existing_record.status not in (
            ConfigRecord.Status.VALIDATED, ConfigRecord.Status.SUBMITTED
        ):
            ctx['errors'] = ['Please save and validate the config before submitting.']
            ctx.update(collaborators_context(request, existing_record,
                        add_url_name='config_record_access_group_add',
                        revoke_url_name='config_record_access_group_revoke',
                    ))
            return render(request, 'config-record-create.html', ctx)

        # Submit
        try:
            with transaction.atomic():
                config_record = existing_record or ConfigRecord.objects.create(
                    name=name,
                    data=content,
                    format=fmt,
                    family=family,
                    status=ConfigRecord.Status.DRAFT,
                    is_catalog=(section == 'catalog'),
                    created_by=request.user,
                    updated_by=request.user,
                )
                if action == 'submit':
                    vd = validator.validated_data
                    family = config_record.family

                    def _create_entity(kind, instance):
                        e = Entity.objects.create(
                            family=family,
                            kind=kind,
                            name=instance.name,
                            created_by=request.user,
                        )
                        EntityVersion.objects.create(
                            entity=e,
                            version=1,
                            schema_version='v1',
                            metadata=instance.model_dump(mode='json'),
                            is_current=True,
                            created_by=request.user,
                        )
                        config_record.entities.add(e)
                        return e

                    def _link(source, label, target):
                        EntityRelationship.objects.create(
                            source=source,
                            target=target,
                            label=label,
                            created_by=request.user,
                        )

                    # Project (root entity — gets Admin binding and optional CatalogEntry)
                    project_entity = _create_entity('project', vd['project'])
                    admin_role = AccessRole.objects.filter(name='Admin').first()
                    if admin_role:
                        UserResourceBinding.objects.get_or_create(
                            user=request.user,
                            content_type=ContentType.objects.get_for_model(Entity),
                            object_id=project_entity.pk,
                            defaults={'role': admin_role},
                        )

                    # Project runs — project 'runs' project_run
                    run_entities = {}
                    for pr in vd['project_runs']:
                        run_entity = _create_entity('project_run', pr)
                        run_entities[pr.name] = run_entity
                        _link(project_entity, 'runs', run_entity)

                    # Models — project_run 'requires' model
                    # Keyed by (run_name, model_name) to avoid collisions when multiple runs share model names.
                    model_entities = {}
                    for run_instance, model_instance in [
                        (run, m)
                        for run in vd['project_runs']
                        for m in validator._run_models.get(run.name, [])
                    ]:
                        model_entity = _create_entity('model', model_instance)
                        model_entities[(run_instance.name, model_instance.name)] = model_entity
                        _link(run_entities[run_instance.name], 'requires', model_entity)

                    # Teams — project '_contains' team + team 'affiliated' model
                    team_entities = {}
                    for t in vd['teams']:
                        team_entity = _create_entity('team', t)
                        team_entities[t.name] = team_entity
                        _link(project_entity, '_contains', team_entity)

                    for (run_name, model_name), model_entity in model_entities.items():
                        model_schema = next(
                            (m for m in vd['models'] if m.name == model_name), None
                        )
                        if model_schema and model_schema.modeling_team in team_entities:
                            _link(team_entities[model_schema.modeling_team], 'affiliated', model_entity)

                    # Handoffs — model 'handoff' model (per project_run topology)
                    for run_instance in vd['project_runs']:
                        run_model_entities = {
                            model_name: ent
                            for (run_name, model_name), ent in model_entities.items()
                            if run_name == run_instance.name
                        }
                        for entry in run_instance.topology:
                            from_entity = run_model_entities.get(entry.from_model)
                            to_entity = run_model_entities.get(entry.to_model)
                            if from_entity and to_entity and from_entity.pk != to_entity.pk:
                                rel, created = EntityRelationship.objects.get_or_create(
                                    source=from_entity,
                                    target=to_entity,
                                    label='handoff',
                                    defaults={
                                        'metadata': {"handoffs": [h.model_dump() for h in entry.handoffs]},
                                        'created_by': request.user,
                                    },
                                )
                                if not created:
                                    existing = rel.metadata.get('handoffs', [])
                                    rel.metadata = {"handoffs": existing + [h.model_dump() for h in entry.handoffs]}
                                    rel.save(update_fields=['metadata'])

                    config_record.status = ConfigRecord.Status.SUBMITTED
                    config_record.save(update_fields=['status'])

                    if config_record.is_catalog:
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
            ctx['errors'] = [f'A config record named "{name}" already exists. Please choose a different name.']
            if existing_record:
                ctx.update(collaborators_context(request, existing_record,
                        add_url_name='config_record_access_group_add',
                        revoke_url_name='config_record_access_group_revoke',
                    ))
            return render(request, 'config-record-create.html', ctx)
        except Exception as e:
            ctx['errors'] = [f'Unexpected error: {str(e)}']
            if existing_record:
                ctx.update(collaborators_context(request, existing_record,
                        add_url_name='config_record_access_group_add',
                        revoke_url_name='config_record_access_group_revoke',
                    ))
            return render(request, 'config-record-create.html', ctx)
