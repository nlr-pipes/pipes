from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from pipes.accounts.auth import APIKeyAuthentication
from pipes.catalog.models import Catalog, CatalogItemStatus
from pipes.catalog.serializers import (
    CatalogDetailSerializer,
    CatalogGroupSerializer,
    CatalogItemSlimSerializer,
    CatalogItemFullSerializer,
)
from pipes.catalog.helpers.utils import get_visible_catalogs
from pipes.catalog.helpers.visibility import status_visible_items


class CatalogItemsAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = []

    @extend_schema(
        tags=['Catalogs'],
        parameters=[
            OpenApiParameter('id', OpenApiTypes.INT, OpenApiParameter.PATH, description='Catalog ID', required=True),
            OpenApiParameter('status', OpenApiTypes.STR, description='Filter by status: curation_required, in_curation or version_curated'),
            OpenApiParameter('full', OpenApiTypes.BOOL, description='Return full items (adds note, group and live metadata; metadata is null for a status-only row)'),
            OpenApiParameter('q', OpenApiTypes.STR, description='Search term — matches against the live metadata only'),
        ],
        responses={200: CatalogDetailSerializer, 403: None, 404: None},
        summary='List items within a catalog, each with a group field (dict or null)',
    )
    def get(self, request, pk):
        try:
            catalog = Catalog.objects.prefetch_related('groups').get(pk=pk)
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

        if status_filter and status_filter not in CatalogItemStatus.values:
            return Response(
                {'error': 'invalid_status',
                 'message': f"status must be one of: {', '.join(CatalogItemStatus.values)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        qs = status_visible_items(user, catalog=catalog)
        if status_filter:
            qs = qs.filter(status=status_filter)
        if q:
            qs = qs.filter(live_metadata__icontains=q)
        qs = qs.select_related('entity', 'catalog', 'group').order_by('pk')

        # Slim rows also carry the item's group (summary dict or null).
        serializer_class = CatalogItemFullSerializer if include_full else CatalogItemSlimSerializer
        items_data = []
        for item in qs:
            row = dict(serializer_class(item, context={'request': request}).data)
            row['group'] = CatalogGroupSerializer(item.group).data if item.group_id else None
            items_data.append(row)

        data = CatalogDetailSerializer(catalog, context={'request': request}).data
        data.pop('item_count', None)
        data.pop('groups', None)
        data['items'] = items_data
        return Response(data)
