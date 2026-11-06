from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from pipes.accounts.auth import APIKeyAuthentication
from pipes.catalog.models import CatalogItem
from pipes.catalog.serializers import CatalogItemFullSerializer
from pipes.catalog.helpers.utils import get_visible_catalog_items


class CatalogItemDetailAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = []

    @extend_schema(
        tags=['Catalog Items'],
        responses={200: CatalogItemFullSerializer, 403: None, 404: None},
        summary='Retrieve a catalog item with full metadata',
    )
    def get(self, request, pk):
        try:
            item = CatalogItem.objects.select_related('entity', 'entity_version').prefetch_related('catalogs').get(pk=pk)
        except CatalogItem.DoesNotExist:
            return Response(
                {'error': 'not_found', 'message': f'CatalogItem with id={pk} does not exist.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        user = request.user
        curated_only = not getattr(user, 'is_superuser', False)
        # No single catalog in scope here — OR-across-catalogs visibility (ADR 0020 §4).
        visible_qs = get_visible_catalog_items(user, item.entity.kind, curated_only=curated_only)
        if not visible_qs.filter(pk=item.pk).exists():
            return Response(
                {'error': 'forbidden', 'message': 'You do not have access to this catalog item.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        return Response(CatalogItemFullSerializer(item).data)
