import tomllib

from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response

from pipes.configloader.validator import ConfigValidator


class ConfigFileValidateAPI(APIView):
    """
    API endpoint for validating config data.
    """

    def post(self, request, *args, **kwargs):
        try:
            data = request.data.get('data', '')
            if not data:
                return Response(
                    {'error': 'Please include "data" key in the request body.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Parse TOML string to dictionary
            try:
                parsed_data = tomllib.loads(data)
            except tomllib.TOMLDecodeError as e:
                return Response(
                    {'errors': [f'Invalid TOML format: {str(e)}']},
                    status=status.HTTP_400_BAD_REQUEST
                )

            validator = ConfigValidator(parsed_data)
            if validator.validate():
                return Response({'message': 'Validation successful.'}, status=status.HTTP_200_OK)
            else:
                return Response(
                    {'errors': validator.errors},
                    status=status.HTTP_400_BAD_REQUEST
                )
        except Exception as e:
            return Response(
                {'error': f'An error occurred during validation: {str(e)}'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
