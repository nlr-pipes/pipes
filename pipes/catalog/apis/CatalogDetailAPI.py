from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from pipes.accounts.auth import APIKeyAuthentication
from pipes.catalog.models import Catalog
from pipes.catalog.serializers import CatalogDetailSerializer
from pipes.catalog.helpers.utils import get_visible_catalogs


class CatalogDetailAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = []

    @extend_schema(
        tags=['Catalogs'],
        responses={200: CatalogDetailSerializer, 403: None, 404: None},
        summary='Retrieve catalog metadata, item_count, and groups',
    )
    def get(self, request, pk):
        try:
            catalog = Catalog.objects.prefetch_related('groups').get(pk=pk)
        except Catalog.DoesNotExist:
            return Response(
                {'error': 'not_found', 'message': f'Catalog with id={pk} does not exist.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not get_visible_catalogs(request.user).filter(pk=catalog.pk).exists():
            return Response(
                {'error': 'forbidden', 'message': 'You do not have access to this catalog.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        return Response(CatalogDetailSerializer(catalog, context={'request': request}).data)
