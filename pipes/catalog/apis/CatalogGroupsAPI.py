from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from pipes.accounts.auth import APIKeyAuthentication
from pipes.catalog.models import Catalog
from pipes.catalog.serializers import CatalogGroupSerializer
from pipes.catalog.helpers.utils import get_visible_catalogs


class CatalogGroupsAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = []

    @extend_schema(
        responses={200: CatalogGroupSerializer(many=True), 403: None, 404: None},
        summary='List groups within a specific catalog',
    )
    def get(self, request, pk):
        try:
            catalog = Catalog.objects.get(pk=pk)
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

        groups = catalog.groups.order_by('order', 'name')
        return Response(CatalogGroupSerializer(groups, many=True).data)
