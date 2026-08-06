from django.db import transaction
from rest_framework import status
from rest_framework.authentication import SessionAuthentication

from pipes.accounts.authentication import APIKeyAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from pipes.config.models import ConfigRecord
from pipes.config.parser import parse_config_content
from pipes.config.views.ConfigRecordUpdateView import _ingest_catalog_items
from pipes.domain.models import Entity, EntityVersion, EntityRelationship
from pipes.family.utils import get_validator_class


class ConfigSubmitAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        content = (request.data.get('content') or '').strip()
        fmt = (request.data.get('format') or '').strip().upper()
        name = (request.data.get('name') or '').strip()
        kind = (request.data.get('kind') or 'project').strip()
        family = (request.data.get('family') or 'default').strip()

        if not content:
            return Response({'errors': ["'content' is required."]}, status=status.HTTP_400_BAD_REQUEST)
        if fmt not in ('TOML', 'JSON', 'YAML'):
            return Response({'errors': ["'format' must be TOML, JSON, or YAML."]}, status=status.HTTP_400_BAD_REQUEST)
        if not name:
            return Response({'errors': ["'name' is required."]}, status=status.HTTP_400_BAD_REQUEST)

        data, parse_errors = parse_config_content(content, fmt)
        if parse_errors:
            return Response({'errors': parse_errors}, status=status.HTTP_400_BAD_REQUEST)

        ValidatorClass = get_validator_class(family)
        validator = ValidatorClass(data, kind=kind)
        if not validator.validate():
            return Response({'errors': validator.errors}, status=status.HTTP_400_BAD_REQUEST)

        # Catalog ingestion — no project hierarchy, just entity + catalog entry per item
        if kind in ('catalog_model', 'catalog_dataset'):
            try:
                with transaction.atomic():
                    config_record = ConfigRecord.objects.create(
                        name=name, data=content, format=fmt, family=family,
                        status=ConfigRecord.Status.SUBMITTED,
                        created_by=request.user, updated_by=request.user,
                        context_kind=kind,
                    )
                    # Resolve optional catalog target
                    catalog = None
                    catalog_pk = request.data.get('catalog', '')
                    if catalog_pk:
                        from pipes.catalog.models import Catalog
                        try:
                            catalog = Catalog.objects.get(pk=int(catalog_pk))
                        except (Catalog.DoesNotExist, ValueError):
                            catalog = None
                    entity_pks = _ingest_catalog_items(validator, config_record, kind, family, request.user, catalog=catalog)
                kind_label = 'model' if kind == 'catalog_model' else 'dataset'
                return Response(
                    {'config_id': config_record.pk, 'catalog_items': entity_pks,
                     'message': f'{len(entity_pks)} catalog {kind_label}{"" if len(entity_pks) == 1 else "s"} published.'},
                    status=status.HTTP_201_CREATED,
                )
            except Exception as e:
                return Response({'errors': [str(e)]}, status=status.HTTP_400_BAD_REQUEST)

        if validator.operation_mode == 'update':
            return Response(
                {'errors': ['Update mode (project_id) is not yet implemented.']},
                status=status.HTTP_400_BAD_REQUEST,
            )

        vd = validator.validated_data

        try:
            with transaction.atomic():
                config_record = ConfigRecord.objects.create(
                    name=name,
                    data=content,
                    format=fmt,
                    family='default',
                    status=ConfigRecord.Status.SUBMITTED,
                    created_by=request.user,
                    updated_by=request.user,
                )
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

                # Project
                project_entity = _create_entity('project', vd['project'])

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

                # Teams — team 'affiliated' model + project '_contains' team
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

                return Response(
                    {'id': config_record.pk, 'entity_id': project_entity.pk},
                    status=status.HTTP_201_CREATED,
                )

        except Exception:
            return Response(
                {'errors': ['An unexpected error occurred. Please try again.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
