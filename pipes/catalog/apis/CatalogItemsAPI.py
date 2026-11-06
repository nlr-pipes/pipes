from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from pipes.accounts.auth import APIKeyAuthentication
from pipes.catalog.models import Catalog, CatalogCurationItem
from pipes.catalog.serializers import (
    CatalogDetailSerializer,
    CatalogItemSlimSerializer,
    CatalogItemFullSerializer,
)
from pipes.catalog.helpers.utils import get_visible_catalog_items, get_visible_catalogs


class CatalogItemsAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = []

    @extend_schema(
        tags=['Catalogs'],
        parameters=[
            OpenApiParameter('id', OpenApiTypes.INT, OpenApiParameter.PATH, description='Catalog ID', required=True),
            OpenApiParameter('status', OpenApiTypes.STR, description='Filter by status — admin-only for non-curated values'),
            OpenApiParameter('full', OpenApiTypes.BOOL, description='Return full items (adds note and metadata fields)'),
            OpenApiParameter('q', OpenApiTypes.STR, description='Search term — matches against name, description, and all metadata fields'),
        ],
        responses={200: CatalogDetailSerializer, 403: None, 404: None},
        summary='List items within a catalog, each with a group field (dict or null)',
    )
    def get(self, request, pk):
        try:
            catalog = Catalog.objects.prefetch_related('groups', 'groups__items').get(pk=pk)
        except Catalog.DoesNotExist:
            return Response(
                {'error': 'not_found', 'message': f'Catalog with id={pk} does not exist.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        user = request.user
        if not get_visible_catalogs(user).filter(pk=catalog.pk).exists():
            return Response(
                {'error': 'forbidden', 'message': 'You do not have access to this catalog.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        status_filter = request.query_params.get('status')
        include_full = request.query_params.get('full', '').lower() == 'true'
        q = request.query_params.get('q', '').strip()

        curated_only = not getattr(user, 'is_superuser', False)
        serializer_class = CatalogItemFullSerializer if include_full else CatalogItemSlimSerializer

        all_visible = []
        for k in ['catalog_model', 'catalog_dataset']:
            qs = get_visible_catalog_items(user, k, curated_only=curated_only, catalog=catalog)
            qs = qs.filter(catalogs=catalog)
            if status_filter:
                qs = qs.filter(curation_entries__catalog=catalog, curation_entries__status=status_filter)
            if q:
                qs = qs.filter(entity_version__metadata__icontains=q)
            qs = qs.select_related('entity', 'entity_version').prefetch_related('catalogs')
            all_visible.extend(qs)

        # Build item_pk → group mapping (first group wins if item belongs to multiple)
        item_to_group = {}
        for group in catalog.groups.all():
            group_data = {'id': group.pk, 'name': group.name, 'description': group.description, 'order': group.order}
            for member in group.items.all():
                if member.pk not in item_to_group:
                    item_to_group[member.pk] = group_data

        items_data = []
        for item in all_visible:
            row = dict(serializer_class(item).data)
            row.pop('catalogs', None)
            row['group'] = item_to_group.get(item.pk)
            items_data.append(row)

        data = CatalogDetailSerializer(catalog).data
        data.pop('item_count', None)
        data.pop('groups', None)
        data['items'] = items_data
        return Response(data)
