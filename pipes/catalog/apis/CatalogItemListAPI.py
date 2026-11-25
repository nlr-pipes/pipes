from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from pipes.accounts.auth import APIKeyAuthentication
from pipes.catalog.models import CatalogItemStatus
from pipes.catalog.serializers import CatalogItemSlimSerializer, CatalogItemFullSerializer
from pipes.catalog.helpers.visibility import status_visible_items


class CatalogItemListAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = []  # allow unauthenticated — visibility filtered in queryset

    @extend_schema(
        tags=['Catalog Items'],
        parameters=[
            OpenApiParameter('kind', OpenApiTypes.STR, description='Filter by entity kind (catalog_model, catalog_dataset)'),
            OpenApiParameter('status', OpenApiTypes.STR, description='Filter by status: curation_required, in_curation or version_curated'),
            OpenApiParameter('family', OpenApiTypes.STR, description='Filter by entity family slug'),
            OpenApiParameter('full', OpenApiTypes.BOOL, description='Return full item (adds note, group and live metadata; metadata is null for a status-only row)'),
            OpenApiParameter('q', OpenApiTypes.STR, description='Search term — matches against the live metadata only'),
        ],
        responses={200: CatalogItemSlimSerializer(many=True)},
        summary='List all visible catalog items',
    )
    def get(self, request):
        user = request.user
        kind = request.query_params.get('kind')
        status_filter = request.query_params.get('status')
        family = request.query_params.get('family')
        include_metadata = request.query_params.get('full', '').lower() == 'true'
        q = request.query_params.get('q', '').strip()

        if kind and kind not in ['catalog_model', 'catalog_dataset']:
            return Response(
                {'error': 'invalid_kind', 'message': 'kind must be one of: catalog_model, catalog_dataset'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if status_filter and status_filter not in CatalogItemStatus.values:
            return Response(
                {'error': 'invalid_status',
                 'message': f"status must be one of: {', '.join(CatalogItemStatus.values)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        qs = status_visible_items(user, kind or None)
        if status_filter:
            qs = qs.filter(status=status_filter)
        if family:
            qs = qs.filter(entity__family=family)
        if q:
            qs = qs.filter(live_metadata__icontains=q)
        items = qs.select_related('entity', 'catalog', 'group').order_by('pk')

        serializer_class = CatalogItemFullSerializer if include_metadata else CatalogItemSlimSerializer
        return Response(serializer_class(items, many=True, context={'request': request}).data)
