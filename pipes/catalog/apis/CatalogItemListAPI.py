from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from pipes.accounts.auth import APIKeyAuthentication
from pipes.catalog.serializers import CatalogItemSlimSerializer, CatalogItemFullSerializer
from pipes.catalog.helpers.utils import get_visible_catalog_items


class CatalogItemListAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = []  # allow unauthenticated — visibility filtered in queryset

    @extend_schema(
        tags=['Catalog Items'],
        parameters=[
            OpenApiParameter('kind', OpenApiTypes.STR, description='Filter by entity kind (catalog_model, catalog_dataset)'),
            OpenApiParameter('status', OpenApiTypes.STR, description='Filter by status — admin-only for non-curated values'),
            OpenApiParameter('family', OpenApiTypes.STR, description='Filter by entity family slug'),
            OpenApiParameter('full', OpenApiTypes.BOOL, description='Return full item (adds catalogs and metadata fields)'),
            OpenApiParameter('q', OpenApiTypes.STR, description='Search term — matches against name, description, and all metadata fields'),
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

        curated_only = not getattr(user, 'is_superuser', False)

        kinds = ['catalog_model', 'catalog_dataset']
        if kind in kinds:
            kinds = [kind]

        items = []
        for k in kinds:
            qs = get_visible_catalog_items(user, k, curated_only=curated_only)
            if status_filter:
                # No single catalog in scope here — matches if the item holds this
                # status in at least one of its catalogs (ADR 0020 §4).
                qs = qs.filter(curation_entries__status=status_filter).distinct()
            if family:
                qs = qs.filter(entity__family=family)
            if q:
                qs = qs.filter(entity_version__metadata__icontains=q)
            qs = qs.select_related('entity', 'entity_version').prefetch_related('catalogs')
            items.extend(qs)

        serializer_class = CatalogItemFullSerializer if include_metadata else CatalogItemSlimSerializer
        return Response(serializer_class(items, many=True).data)
