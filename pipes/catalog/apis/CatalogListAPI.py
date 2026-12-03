from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema, OpenApiParameter
from drf_spectacular.types import OpenApiTypes

from pipes.accounts.auth import APIKeyAuthentication
from pipes.catalog.serializers import CatalogListSerializer
from pipes.catalog.helpers.utils import get_visible_catalogs


class CatalogListAPI(APIView):
    authentication_classes = [APIKeyAuthentication, SessionAuthentication]
    permission_classes = []

    @extend_schema(
        tags=['Catalogs'],
        parameters=[
            OpenApiParameter('family', OpenApiTypes.STR, description='Filter to catalogs containing items from this family slug'),
        ],
        responses={200: CatalogListSerializer(many=True)},
        summary='List catalogs visible to the caller',
    )
    def get(self, request):
        catalogs = get_visible_catalogs(request.user)
        family = request.query_params.get('family')
        if family:
            catalogs = catalogs.filter(catalog_items__entity__family=family).distinct()
        return Response(CatalogListSerializer(catalogs, many=True, context={'request': request}).data)
