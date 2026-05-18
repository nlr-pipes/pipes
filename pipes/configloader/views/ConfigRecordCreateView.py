from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import render, redirect
from django.urls import reverse
from django.views import View

from pipes.configloader.models import ConfigRecord
from pipes.configloader.parser import parse_config_content
from pipes.configloader.validator import ConfigValidator
from pipes.intake.models import IntakeRecord
from pipes.project.models import Project
from django.contrib.contenttypes.models import ContentType
from django.db import transaction, IntegrityError


VALID_FORMATS = ('TOML', 'JSON', 'YAML')


def _collaborators_context(request, record):
    from pipes.access.models import AccessGroup, AccessRole, GroupMembership, GroupResourceBinding, UserResourceBinding
    from pipes.access.utils import user_has_role_on_object
    ct = ContentType.objects.get_for_model(ConfigRecord)

    group_bindings = GroupResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk
    ).select_related('group')

    # Flat collaborator rows for the table: one row per (user, group) pair
    collaborator_rows = []
    seen = set()

    # Direct user bindings (Group = —)
    for ub in UserResourceBinding.objects.filter(
        content_type=ct, object_id=record.pk
    ).select_related('user', 'role'):
        key = (ub.user_id, None)
        if key not in seen:
            seen.add(key)
            collaborator_rows.append({
                'user': ub.user,
                'role': ub.role,
                'group': None,
            })

    # Group members via active bindings
    for gb in group_bindings:
        for m in GroupMembership.objects.filter(group=gb.group).select_related('user', 'role'):
            key = (m.user_id, gb.group_id)
            if key not in seen:
                seen.add(key)
                collaborator_rows.append({
                    'user': m.user,
                    'role': m.role,
                    'group': gb.group,
                })

    collaborator_rows.sort(key=lambda r: (r['user'].email, r['group'].name if r['group'] else ''))

    return {
        'group_bindings': group_bindings,
        'collaborator_rows': collaborator_rows,
        'user_groups': AccessGroup.objects.filter(memberships__user=request.user),
        'is_admin': user_has_role_on_object(request.user, record, min_level=4),
        'creator': record.created_by,
    }


class ConfigRecordCreateView(LoginRequiredMixin, View):

    def get(self, request, *args, **kwargs):
        ctx = {'right_sidebar_expanded': True}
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
                ctx.update(_collaborators_context(request, record))
                if record.status == ConfigRecord.Status.SUBMITTED:
                    from pipes.intake.models import IntakeRecord
                    from pipes.project.models import Project
                    ct = ContentType.objects.get_for_model(record)
                    intake = IntakeRecord.objects.filter(
                        source_content_type=ct,
                        source_object_id=record.pk,
                    ).select_related('target_content_type').first()
                    if intake and intake.target_content_type.model_class() is Project:
                        try:
                            ctx['linked_project'] = Project.objects.get(pk=intake.target_object_id)
                        except Project.DoesNotExist:
                            pass
            except ConfigRecord.DoesNotExist:
                pass
        return render(request, 'config-record-create.html', ctx)

    def post(self, request, *args, **kwargs):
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
                    validator = ConfigValidator(data)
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
                            status=new_status,
                            created_by=request.user,
                            updated_by=request.user,
                        )

                ctx['record'] = config_record
                if new_status == ConfigRecord.Status.VALIDATED:
                    messages.success(request, f'"{name}" ({fmt}) saved and validated successfully. Ready to submit.')
                    return redirect(f"{reverse('config_record_create')}?id={config_record.pk}")
                else:
                    if validation_errors:
                        ctx['errors'] = validation_errors
                    else:
                        messages.warning(request, f'"{name}" saved as draft — validation did not pass.')
                    ctx.update(_collaborators_context(request, config_record))
                    return render(request, 'config-record-create.html', ctx)
            except IntegrityError:
                ctx['errors'] = [f'A config record named "{name}" already exists. Please choose a different name.']
                if existing_record:
                    ctx.update(_collaborators_context(request, existing_record))
                return render(request, 'config-record-create.html', ctx)
            except Exception as e:
                ctx['errors'] = [f'Unexpected error: {str(e)}']
                if existing_record:
                    ctx.update(_collaborators_context(request, existing_record))
                return render(request, 'config-record-create.html', ctx)

        if not content:
            ctx['errors'] = ['Configuration content is required.']
            if existing_record:
                ctx.update(_collaborators_context(request, existing_record))
            return render(request, 'config-record-create.html', ctx)

        # Parse and validate for submit
        data, parse_errors = parse_config_content(content, fmt)
        if parse_errors:
            ctx['errors'] = [f'[{fmt}] {e}' for e in parse_errors]
            return render(request, 'config-record-create.html', ctx)

        if 'type' not in data:
            data['type'] = 'project'

        validator = ConfigValidator(data)
        if not validator.validate():
            ctx['errors'] = [f'[{fmt}] {e}' for e in validator.errors]
            if existing_record:
                ctx.update(_collaborators_context(request, existing_record))
            return render(request, 'config-record-create.html', ctx)

        if action == 'submit' and existing_record and existing_record.status not in (
            ConfigRecord.Status.VALIDATED, ConfigRecord.Status.SUBMITTED
        ):
            ctx['errors'] = ['Please save and validate the config before submitting.']
            ctx.update(_collaborators_context(request, existing_record))
            return render(request, 'config-record-create.html', ctx)

        # Submit
        try:
            with transaction.atomic():
                config_record = existing_record or ConfigRecord.objects.create(
                    name=name,
                    data=content,
                    format=fmt,
                    status=ConfigRecord.Status.DRAFT,
                    created_by=request.user,
                    updated_by=request.user,
                )

                if action == 'submit' and not validator.is_catalog:
                    from pipes.access.models import AccessRole, GroupResourceBinding, UserResourceBinding
                    project = Project.objects.create(
                        metadata=validator.project.model_dump(mode='json'),
                        created_by=request.user,
                        updated_by=request.user,
                    )
                    ct_config = ContentType.objects.get_for_model(ConfigRecord)
                    ct_project = ContentType.objects.get_for_model(Project)
                    IntakeRecord.objects.create(
                        source_content_type=ct_config,
                        source_object_id=config_record.pk,
                        target_content_type=ct_project,
                        target_object_id=project.pk,
                        created_by=request.user,
                    )
                    admin_role, _ = AccessRole.objects.get_or_create(name='Admin', defaults={'level': 4})
                    UserResourceBinding.objects.create(
                        user=request.user,
                        content_type=ct_project,
                        object_id=project.pk,
                        role=admin_role,
                    )
                    config_group_bindings = GroupResourceBinding.objects.filter(
                        content_type=ct_config,
                        object_id=config_record.pk,
                    )
                    GroupResourceBinding.objects.bulk_create(
                        [
                            GroupResourceBinding(
                                group=b.group,
                                content_type=ct_project,
                                object_id=project.pk,
                            )
                            for b in config_group_bindings
                        ],
                        ignore_conflicts=True,
                    )
                    config_record.status = ConfigRecord.Status.SUBMITTED
                    config_record.save(update_fields=['status'])
                    messages.success(request, f'Config submitted and project created successfully.')
                    return redirect(reverse('project_overview', kwargs={'pk': project.pk}))

        except IntegrityError:
            ctx['errors'] = [f'A config record named "{name}" already exists. Please choose a different name.']
            if existing_record:
                ctx.update(_collaborators_context(request, existing_record))
            return render(request, 'config-record-create.html', ctx)
        except Exception as e:
            ctx['errors'] = [f'Unexpected error: {str(e)}']
            if existing_record:
                ctx.update(_collaborators_context(request, existing_record))
            return render(request, 'config-record-create.html', ctx)
