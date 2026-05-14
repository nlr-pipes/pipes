from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from pipes.configloader.validator import ConfigValidator


class ConfigFileCreateAPI(APIView):
    def post(self, request, *args, **kwargs):
        try:
            data = request.data

            if not data:
                return Response(
                    {"error": "Configuration content is required."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Validate the data directly (no TOML parsing needed for JSON)
            validator = ConfigValidator(data)
            if not validator.validate():
                return Response(
                    {"errors": validator.errors}, status=status.HTTP_400_BAD_REQUEST
                )

            # Process the configuration data here
            # For example, save it to the database or perform some action
            return Response(
                {"message": "Configuration processed successfully."},
                status=status.HTTP_201_CREATED,
            )
        except Exception as e:
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
