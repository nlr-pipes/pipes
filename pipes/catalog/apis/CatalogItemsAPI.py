from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from pipes.accounts.auth import APIKeyAuthentication
from pipes.catalog.models import Catalog
from pipes.catalog.serializers import CatalogItemSlimSerializer, CatalogItemFullSerializer
from pipes.catalog.utils import get_visible_catalog_items, get_visible_catalogs


class CatalogItemsAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = []

    @extend_schema(
        parameters=[
            OpenApiParameter('kind', OpenApiTypes.STR, description='Filter by entity kind (catalog_model, catalog_dataset)'),
            OpenApiParameter('status', OpenApiTypes.STR, description='Filter by status — admin-only for non-curated values'),
            OpenApiParameter('family', OpenApiTypes.STR, description='Filter by entity family slug'),
            OpenApiParameter('metadata', OpenApiTypes.BOOL, description='Include full EntityVersion.metadata in each item'),
        ],
        responses={200: CatalogItemSlimSerializer(many=True), 400: None, 403: None, 404: None},
        summary='List items within a specific catalog',
    )
    def get(self, request, pk):
        try:
            catalog = Catalog.objects.get(pk=pk)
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

        kind = request.query_params.get('kind')
        status_filter = request.query_params.get('status')
        family = request.query_params.get('family')
        include_metadata = request.query_params.get('metadata', '').lower() == 'true'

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
            qs = qs.filter(catalogs=catalog)
            if status_filter:
                qs = qs.filter(status=status_filter)
            if family:
                qs = qs.filter(entity__family=family)
            qs = qs.select_related('entity', 'entity_version').prefetch_related('catalogs')
            items.extend(qs)

        serializer_class = CatalogItemFullSerializer if include_metadata else CatalogItemSlimSerializer
        return Response(serializer_class(items, many=True).data)
