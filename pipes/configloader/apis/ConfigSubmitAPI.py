from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from rest_framework import status
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from pipes.access.models import AccessRole, GroupResourceBinding, UserResourceBinding
from pipes.configloader.models import ConfigRecord
from pipes.configloader.parser import parse_config_content
from pipes.configloader.validator import ConfigValidator
from pipes.intake.models import IntakeRecord
from pipes.project.models import Project


class ConfigSubmitAPI(APIView):
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        content = (request.data.get('content') or '').strip()
        fmt = (request.data.get('format') or '').strip().upper()
        name = (request.data.get('name') or '').strip()

        if not content:
            return Response({'errors': ["'content' is required."]}, status=status.HTTP_400_BAD_REQUEST)
        if fmt not in ('TOML', 'JSON', 'YAML'):
            return Response({'errors': ["'format' must be TOML, JSON, or YAML."]}, status=status.HTTP_400_BAD_REQUEST)
        if not name:
            return Response({'errors': ["'name' is required."]}, status=status.HTTP_400_BAD_REQUEST)

        data, parse_errors = parse_config_content(content, fmt)
        if parse_errors:
            return Response({'errors': parse_errors}, status=status.HTTP_400_BAD_REQUEST)

        validator = ConfigValidator(data)
        if not validator.validate():
            return Response({'errors': validator.errors}, status=status.HTTP_400_BAD_REQUEST)

        if validator.is_append_mode:
            return Response(
                {'errors': ['Append mode (project_id) is not yet implemented.']},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            with transaction.atomic():
                config_record, _ = ConfigRecord.objects.update_or_create(
                    name=name,
                    defaults={
                        'data': content,
                        'format': fmt,
                        'status': ConfigRecord.Status.SUBMITTED,
                        'updated_by': request.user,
                    },
                    create_defaults={
                        'created_by': request.user,
                    },
                )

                if validator.is_catalog:
                    return Response(
                        {'errors': ['Catalog intake is not yet implemented.']},
                        status=status.HTTP_501_NOT_IMPLEMENTED,
                    )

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
                GroupResourceBinding.objects.bulk_create([
                    GroupResourceBinding(
                        group=b.group,
                        content_type=ct_project,
                        object_id=project.pk,
                    )
                    for b in config_group_bindings
                ])

                return Response({'id': config_record.pk, 'project_id': project.pk}, status=status.HTTP_201_CREATED)

        except Exception:
            return Response(
                {'errors': ['An unexpected error occurred. Please try again.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
