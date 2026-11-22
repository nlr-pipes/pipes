from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from pipes.accounts.auth import APIKeyAuthentication
from pipes.catalog.serializers import CatalogItemFullSerializer
from pipes.catalog.helpers.visibility import status_visible_items


class CatalogItemDetailAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = []

    @extend_schema(
        tags=['Catalog Items'],
        responses={200: CatalogItemFullSerializer, 404: None},
        summary='Retrieve one per-catalog item copy with its live metadata',
    )
    def get(self, request, pk):
        # A missing item and one the caller cannot see are indistinguishable.
        item = (
            status_visible_items(request.user)
            .select_related('entity', 'catalog', 'group')
            .filter(pk=pk).first()
        )
        if item is None:
            return Response(
                {'error': 'not_found', 'message': f'CatalogItem with id={pk} does not exist.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(CatalogItemFullSerializer(item, context={'request': request}).data)
